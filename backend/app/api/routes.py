"""FastAPI REST API routes for TerraSignal."""

from datetime import date
import json
from pathlib import Path
from typing import Any

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from shapely.geometry import shape
from sqlalchemy.orm import Session

from app.analytics.eda import build_full_eda_report
from app.analytics.vulnerability import VulnerabilityWeights, run_weight_sensitivity_analysis
from app.core.config import Settings, get_settings
from app.core.security import (
    create_access_token,
    get_current_user,
    hash_password,
    rate_limit_dependency,
    verify_password,
)
from app.db.models import (
    AreaOfInterest,
    DatasetRecord,
    InterventionScenario,
    ModelVersion,
    PredictionRecord,
    ProcessingJob,
    Project,
    ReportRecord,
    SpatialUnit,
    User,
)
from app.db.session import SessionLocal, get_db
from app.decisions.optimizer import INTERVENTION_METADATA, InterventionCriteriaWeights
from app.ingestion.base import CredentialsRequiredError, DataValidationError
from app.schemas.api import (
    AOICreate,
    AOIOut,
    DatasetOut,
    IngestRequest,
    InterventionOptimizeIn,
    InterventionScenarioOut,
    MLTrainIn,
    ModelVersionOut,
    ProcessingJobOut,
    ProjectCreate,
    ProjectOut,
    ReportGenerateIn,
    ReportOut,
    TokenOut,
    UserLogin,
    UserOut,
    UserRegister,
    VulnerabilityWeightsIn,
)
from app.services.orchestrator import (
    create_aoi_with_grid,
    create_intervention_scenario,
    execute_ingestion_and_analytics_job,
    generate_aoi_report,
    load_aoi_indicators_dataframe,
    recompute_aoi_vulnerability,
    train_aoi_model_and_persist,
)

router = APIRouter(prefix="/api/v1", dependencies=[Depends(rate_limit_dependency)])


def _get_owned_project(db: Session, project_id: str, user: User) -> Project:
    proj = db.query(Project).filter(Project.id == project_id, Project.owner_id == user.id).first()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")
    return proj


def _get_owned_aoi(db: Session, aoi_id: str, user: User) -> AreaOfInterest:
    aoi = (
        db.query(AreaOfInterest)
        .join(Project, AreaOfInterest.project_id == Project.id)
        .filter(AreaOfInterest.id == aoi_id, Project.owner_id == user.id)
        .first()
    )
    if not aoi:
        raise HTTPException(status_code=404, detail="Area of interest not found")
    return aoi


# ---------------------------------------------------------------------------
# System & Authentication
# ---------------------------------------------------------------------------


@router.get("/system/status")
def system_status(settings: Settings = Depends(get_settings)) -> dict[str, Any]:
    """Return runtime mode and provider credential readiness (booleans only, never secrets)."""
    return {
        "app_name": settings.app_name,
        "environment": settings.app_env,
        "data_mode": settings.terrasignal_data_mode,
        "database_backend": "postgresql_postgis" if settings.is_postgres else "sqlite_local",
        "providers": {
            "usgs_landsat": {
                "configured": bool(settings.usgs_m2m_token or settings.planetary_computer_api_key),
                "docs_url": "https://www.usgs.gov/landsat-missions/landsat-collection-2-surface-temperature",
            },
            "copernicus_cds_era5": {
                "configured": bool(settings.cdsapi_key),
                "docs_url": "https://cds.climate.copernicus.eu/",
            },
            "sentinel2_cdse": {
                "configured": bool(
                    (settings.cdse_client_id and settings.cdse_client_secret)
                    or settings.planetary_computer_api_key
                ),
                "docs_url": "https://dataspace.copernicus.eu/",
            },
            "worldpop": {"configured": True, "docs_url": "https://www.worldpop.org/"},
            "openstreetmap": {"configured": True, "docs_url": "https://www.openstreetmap.org/"},
        },
        "intervention_types": INTERVENTION_METADATA,
    }


@router.post("/auth/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
def register(payload: UserRegister, db: Session = Depends(get_db)) -> TokenOut:
    existing = db.query(User).filter(User.email == payload.email.lower()).first()
    if existing:
        raise HTTPException(status_code=409, detail="Email is already registered")
    user = User(
        email=payload.email.lower(),
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        organization=payload.organization,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_access_token(user.id, {"email": user.email, "role": user.role})
    return TokenOut(access_token=token, user=UserOut.model_validate(user))


@router.post("/auth/login", response_model=TokenOut)
def login(payload: UserLogin, db: Session = Depends(get_db)) -> TokenOut:
    user = db.query(User).filter(User.email == payload.email.lower()).first()
    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    token = create_access_token(user.id, {"email": user.email, "role": user.role})
    return TokenOut(access_token=token, user=UserOut.model_validate(user))


@router.get("/auth/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)) -> UserOut:
    return UserOut.model_validate(current_user)


# ---------------------------------------------------------------------------
# Projects & Areas of Interest
# ---------------------------------------------------------------------------


@router.get("/projects", response_model=list[ProjectOut])
def list_projects(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ProjectOut]:
    rows = (
        db.query(Project)
        .filter(Project.owner_id == current_user.id)
        .order_by(Project.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return [ProjectOut.model_validate(r) for r in rows]


@router.post("/projects", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ProjectOut:
    proj = Project(
        owner_id=current_user.id,
        name=payload.name,
        description=payload.description,
        city_or_region=payload.city_or_region,
    )
    db.add(proj)
    db.commit()
    db.refresh(proj)
    return ProjectOut.model_validate(proj)


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    proj = _get_owned_project(db, project_id, current_user)
    db.delete(proj)
    db.commit()


@router.get("/aois", response_model=list[AOIOut])
def list_aois(
    project_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[AOIOut]:
    q = (
        db.query(AreaOfInterest)
        .join(Project, AreaOfInterest.project_id == Project.id)
        .filter(Project.owner_id == current_user.id)
    )
    if project_id:
        q = q.filter(AreaOfInterest.project_id == project_id)
    rows = q.order_by(AreaOfInterest.created_at.desc()).all()
    return [AOIOut.model_validate(r) for r in rows]


@router.post("/aois", response_model=AOIOut, status_code=status.HTTP_201_CREATED)
def create_aoi(
    payload: AOICreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AOIOut:
    _get_owned_project(db, payload.project_id, current_user)
    aoi = create_aoi_with_grid(
        db=db,
        project_id=payload.project_id,
        name=payload.name,
        geometry_geojson=payload.geometry_geojson,
        grid_resolution_m=payload.grid_resolution_m,
    )
    return AOIOut.model_validate(aoi)


@router.post("/aois/upload-geojson", response_model=AOIOut, status_code=status.HTTP_201_CREATED)
async def upload_aoi_geojson(
    project_id: str = Form(...),
    name: str = Form(...),
    grid_resolution_m: int = Form(250),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current_user: User = Depends(get_current_user),
) -> AOIOut:
    """Safely validate and ingest an uploaded GeoJSON polygon AOI within upload size limits."""
    _get_owned_project(db, project_id, current_user)
    if not (file.filename or "").lower().endswith((".geojson", ".json")):
        raise HTTPException(status_code=400, detail="Only .geojson or .json files are permitted")

    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    raw_bytes = await file.read(max_bytes + 1)
    if len(raw_bytes) > max_bytes:
        raise HTTPException(status_code=413, detail="Uploaded GeoJSON exceeds maximum file size")

    try:
        parsed = json.loads(raw_bytes.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid JSON payload: {exc}") from exc

    geom = parsed
    if parsed.get("type") == "FeatureCollection":
        features = parsed.get("features") or []
        if not features:
            raise HTTPException(status_code=400, detail="FeatureCollection contains no features")
        geom = features[0].get("geometry")
    elif parsed.get("type") == "Feature":
        geom = parsed.get("geometry")

    validated = AOICreate(
        project_id=project_id,
        name=name,
        geometry_geojson=geom,
        grid_resolution_m=grid_resolution_m,
    )
    aoi = create_aoi_with_grid(
        db=db,
        project_id=validated.project_id,
        name=validated.name,
        geometry_geojson=validated.geometry_geojson,
        grid_resolution_m=validated.grid_resolution_m,
    )
    return AOIOut.model_validate(aoi)


@router.get("/aois/{aoi_id}", response_model=AOIOut)
def get_aoi(
    aoi_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AOIOut:
    return AOIOut.model_validate(_get_owned_aoi(db, aoi_id, current_user))


# ---------------------------------------------------------------------------
# Data Ingestion Jobs & Provenance
# ---------------------------------------------------------------------------


def _run_job_in_background(settings: Settings, job_id: str, aoi_id: str, params: dict[str, Any]) -> None:
    db = SessionLocal()
    try:
        execute_ingestion_and_analytics_job(db, settings, job_id, aoi_id, params)
    finally:
        db.close()


@router.post("/aois/{aoi_id}/ingest", response_model=ProcessingJobOut, status_code=status.HTTP_202_ACCEPTED)
def trigger_ingestion(
    aoi_id: str,
    payload: IngestRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current_user: User = Depends(get_current_user),
) -> ProcessingJobOut:
    _get_owned_aoi(db, aoi_id, current_user)
    params = payload.model_dump(mode="json")
    job = ProcessingJob(
        aoi_id=aoi_id,
        job_type="full_ingestion_and_analytics",
        status="queued",
        parameters=params,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    background_tasks.add_task(_run_job_in_background, settings, job.id, aoi_id, params)
    return ProcessingJobOut.model_validate(job)


@router.get("/jobs/{job_id}", response_model=ProcessingJobOut)
def get_job(
    job_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ProcessingJobOut:
    job = (
        db.query(ProcessingJob)
        .join(AreaOfInterest, ProcessingJob.aoi_id == AreaOfInterest.id)
        .join(Project, AreaOfInterest.project_id == Project.id)
        .filter(ProcessingJob.id == job_id, Project.owner_id == current_user.id)
        .first()
    )
    if not job:
        raise HTTPException(status_code=404, detail="Processing job not found")
    return ProcessingJobOut.model_validate(job)


@router.get("/aois/{aoi_id}/jobs", response_model=list[ProcessingJobOut])
def list_aoi_jobs(
    aoi_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ProcessingJobOut]:
    _get_owned_aoi(db, aoi_id, current_user)
    rows = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.aoi_id == aoi_id)
        .order_by(ProcessingJob.created_at.desc())
        .limit(20)
        .all()
    )
    return [ProcessingJobOut.model_validate(r) for r in rows]


@router.get("/aois/{aoi_id}/datasets", response_model=list[DatasetOut])
def list_aoi_datasets(
    aoi_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[DatasetOut]:
    _get_owned_aoi(db, aoi_id, current_user)
    rows = (
        db.query(DatasetRecord)
        .filter(DatasetRecord.aoi_id == aoi_id)
        .order_by(DatasetRecord.temporal_start.desc(), DatasetRecord.provider.asc())
        .all()
    )
    return [DatasetOut.model_validate(r) for r in rows]


# ---------------------------------------------------------------------------
# Executive Overview, Interactive Risk Map & EDA
# ---------------------------------------------------------------------------


@router.get("/aois/{aoi_id}/overview")
def get_executive_overview(
    aoi_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    aoi = _get_owned_aoi(db, aoi_id, current_user)
    df = load_aoi_indicators_dataframe(db, aoi_id)
    datasets = db.query(DatasetRecord).filter(DatasetRecord.aoi_id == aoi_id).all()
    active_model = (
        db.query(ModelVersion)
        .filter(ModelVersion.aoi_id == aoi_id, ModelVersion.is_active.is_(True))
        .order_by(ModelVersion.created_at.desc())
        .first()
    )

    if df.empty:
        return {
            "aoi": AOIOut.model_validate(aoi),
            "has_data": False,
            "latest_date": None,
            "available_dates": [],
            "data_origins": [],
            "completeness_pct": 0.0,
            "kpis": {},
            "risk_distribution": [],
            "model_status": None,
        }

    available_dates = sorted({str(d) for d in df["observation_date"].unique()})
    latest_date = df["observation_date"].max()
    latest = df[df["observation_date"] == latest_date]

    mean_completeness = (
        round(sum(d.completeness_pct for d in datasets) / len(datasets), 2)
        if datasets
        else 100.0
    )

    eda = build_full_eda_report(df)
    return {
        "aoi": AOIOut.model_validate(aoi),
        "has_data": True,
        "latest_date": str(latest_date),
        "available_dates": available_dates,
        "data_origins": sorted(df["data_origin"].unique().tolist()),
        "completeness_pct": mean_completeness,
        "kpis": {
            "lst_mean_c": round(float(latest["lst_celsius"].dropna().mean()), 2),
            "lst_max_c": round(float(latest["lst_celsius"].dropna().max()), 2),
            "air_temp_mean_c": round(float(latest["air_temp_2m_celsius"].dropna().mean()), 2),
            "ndvi_mean": round(float(latest["ndvi_mean"].dropna().mean()), 4),
            "vegetation_coverage_pct": round(
                float(latest["vegetation_coverage_pct"].dropna().mean()), 1
            ),
            "total_population": round(float(latest["population_count"].fillna(0.0).sum()), 0),
            "mean_heat_exposure_index": round(
                float(latest["heat_exposure_index"].dropna().mean()), 3
            ),
            "mean_composite_vulnerability": round(
                float(latest["composite_vulnerability_index"].dropna().mean()), 3
            ),
            "anomalous_cells_latest": int(latest["is_anomaly"].sum()),
        },
        "risk_distribution": eda["population_exposure"]["bands"],
        "temporal_trends": eda["temporal_trends"],
        "model_status": (
            {
                "id": active_model.id,
                "algorithm": active_model.algorithm,
                "task_type": active_model.task_type,
                "validation_strategy": active_model.validation_strategy,
                "metrics": active_model.metrics,
                "baseline_metrics": active_model.baseline_metrics,
                "created_at": active_model.created_at.isoformat(),
            }
            if active_model
            else None
        ),
    }


@router.get("/aois/{aoi_id}/map-features")
def get_map_features(
    aoi_id: str,
    observation_date: date | None = None,
    cluster_id: int | None = None,
    only_anomalies: bool = False,
    limit: int = Query(500, ge=1, le=1500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Return GeoJSON FeatureCollection of spatial units + indicators for MapLibre GL JS."""
    _get_owned_aoi(db, aoi_id, current_user)
    df = load_aoi_indicators_dataframe(db, aoi_id)
    if df.empty:
        return {"type": "FeatureCollection", "features": [], "observation_date": None, "total": 0}

    target_date = observation_date or df["observation_date"].max()
    sub = df[df["observation_date"] == target_date].copy()
    if cluster_id is not None:
        sub = sub[sub["cluster_id"] == cluster_id]
    if only_anomalies:
        sub = sub[sub["is_anomaly"].astype(bool)]

    total = len(sub)
    sub = sub.iloc[offset : offset + limit]

    features = []
    for _, r in sub.iterrows():
        props = {
            "spatial_unit_id": r["spatial_unit_id"],
            "cell_code": r["cell_code"],
            "neighborhood_name": r["neighborhood_name"],
            "centroid_lon": r["centroid_lon"],
            "centroid_lat": r["centroid_lat"],
            "area_km2": r["area_km2"],
            "observation_date": str(r["observation_date"]),
            "season": r["season"],
            "data_origin": r["data_origin"],
            "lst_celsius": r["lst_celsius"],
            "lst_valid_pixel_ratio": r["lst_valid_pixel_ratio"],
            "air_temp_2m_celsius": r["air_temp_2m_celsius"],
            "relative_humidity_pct": r["relative_humidity_pct"],
            "wind_speed_10m_ms": r["wind_speed_10m_ms"],
            "ndvi_mean": r["ndvi_mean"],
            "vegetation_coverage_pct": r["vegetation_coverage_pct"],
            "population_count": r["population_count"],
            "population_density_km2": r["population_density_km2"],
            "building_footprint_ratio": r["building_footprint_ratio"],
            "road_density_km_km2": r["road_density_km_km2"],
            "green_space_ratio": r["green_space_ratio"],
            "impervious_proxy_ratio": r["impervious_proxy_ratio"],
            "heat_exposure_index": r["heat_exposure_index"],
            "population_vulnerability_index": r["population_vulnerability_index"],
            "environmental_sensitivity_index": r["environmental_sensitivity_index"],
            "adaptation_potential_index": r["adaptation_potential_index"],
            "composite_vulnerability_index": r["composite_vulnerability_index"],
            "cluster_id": r["cluster_id"],
            "is_anomaly": bool(r["is_anomaly"]),
            "anomaly_score": r["anomaly_score"],
        }
        features.append({"type": "Feature", "properties": props, "geometry": r["geometry_geojson"]})

    return {
        "type": "FeatureCollection",
        "observation_date": str(target_date),
        "total": total,
        "features": features,
    }


@router.get("/aois/{aoi_id}/eda")
def get_aoi_eda(
    aoi_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    _get_owned_aoi(db, aoi_id, current_user)
    df = load_aoi_indicators_dataframe(db, aoi_id)
    if df.empty:
        raise HTTPException(status_code=404, detail="No processed indicator data available for AOI")
    return build_full_eda_report(df)


# ---------------------------------------------------------------------------
# Vulnerability Framework & Sensitivity Analysis
# ---------------------------------------------------------------------------


@router.post("/aois/{aoi_id}/vulnerability/recompute")
def recompute_vulnerability(
    aoi_id: str,
    payload: VulnerabilityWeightsIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    _get_owned_aoi(db, aoi_id, current_user)
    weights = VulnerabilityWeights(
        heat_exposure=payload.heat_exposure,
        population_vulnerability=payload.population_vulnerability,
        environmental_sensitivity=payload.environmental_sensitivity,
    )
    try:
        sensitivity = recompute_aoi_vulnerability(db, aoi_id, weights)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"applied_weights": weights.normalized().__dict__, "sensitivity": sensitivity}


@router.get("/aois/{aoi_id}/vulnerability/sensitivity")
def get_vulnerability_sensitivity(
    aoi_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    _get_owned_aoi(db, aoi_id, current_user)
    df = load_aoi_indicators_dataframe(db, aoi_id)
    if df.empty:
        raise HTTPException(status_code=404, detail="No processed indicator data available")
    return run_weight_sensitivity_analysis(df)


# ---------------------------------------------------------------------------
# AI / ML Lab Endpoints
# ---------------------------------------------------------------------------


@router.post("/aois/{aoi_id}/ml/train", response_model=ModelVersionOut, status_code=status.HTTP_201_CREATED)
def train_ml_model(
    aoi_id: str,
    payload: MLTrainIn,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current_user: User = Depends(get_current_user),
) -> ModelVersionOut:
    _get_owned_aoi(db, aoi_id, current_user)
    try:
        mv = train_aoi_model_and_persist(
            db=db,
            settings=settings,
            aoi_id=aoi_id,
            algorithm=payload.algorithm,
            task_type=payload.task_type,
            target_column=payload.target_column,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ModelVersionOut.model_validate(mv)


@router.get("/aois/{aoi_id}/ml/models", response_model=list[ModelVersionOut])
def list_ml_models(
    aoi_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ModelVersionOut]:
    _get_owned_aoi(db, aoi_id, current_user)
    rows = (
        db.query(ModelVersion)
        .filter(ModelVersion.aoi_id == aoi_id)
        .order_by(ModelVersion.created_at.desc())
        .all()
    )
    return [ModelVersionOut.model_validate(r) for r in rows]


@router.get("/ml/models/{model_id}/predictions")
def get_model_predictions(
    model_id: str,
    limit: int = Query(300, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    mv = (
        db.query(ModelVersion)
        .join(AreaOfInterest, ModelVersion.aoi_id == AreaOfInterest.id)
        .join(Project, AreaOfInterest.project_id == Project.id)
        .filter(ModelVersion.id == model_id, Project.owner_id == current_user.id)
        .first()
    )
    if not mv:
        raise HTTPException(status_code=404, detail="Model version not found")

    rows = (
        db.query(PredictionRecord, SpatialUnit)
        .join(SpatialUnit, PredictionRecord.spatial_unit_id == SpatialUnit.id)
        .filter(PredictionRecord.model_version_id == model_id)
        .offset(offset)
        .limit(limit)
        .all()
    )
    return {
        "model": ModelVersionOut.model_validate(mv),
        "predictions": [
            {
                "cell_code": u.cell_code,
                "neighborhood_name": u.neighborhood_name,
                "centroid_lon": u.centroid_lon,
                "centroid_lat": u.centroid_lat,
                "target_date": str(p.target_date),
                "predicted_value": p.predicted_value,
                "observed_value": p.observed_value,
                "residual_std": p.residual_std,
                "lower_bound_95": p.lower_bound_95,
                "upper_bound_95": p.upper_bound_95,
                "top_shap_drivers": p.top_shap_drivers,
            }
            for p, u in rows
        ],
    }


# ---------------------------------------------------------------------------
# Adaptation Scenario Planner
# ---------------------------------------------------------------------------


@router.post(
    "/aois/{aoi_id}/interventions/optimize",
    response_model=InterventionScenarioOut,
    status_code=status.HTTP_201_CREATED,
)
def optimize_interventions(
    aoi_id: str,
    payload: InterventionOptimizeIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> InterventionScenarioOut:
    _get_owned_aoi(db, aoi_id, current_user)
    weights = InterventionCriteriaWeights(
        heat_exposure=payload.heat_exposure_weight,
        population_exposure=payload.population_exposure_weight,
        vegetation_deficit=payload.vegetation_deficit_weight,
        feasibility=payload.feasibility_weight,
    )
    try:
        scenario = create_intervention_scenario(
            db=db,
            aoi_id=aoi_id,
            name=payload.name,
            intervention_type=payload.intervention_type,
            weights=weights,
            budget_limit=payload.budget_limit,
            unit_cost_assumption=payload.unit_cost_assumption,
            top_n=payload.top_n,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return InterventionScenarioOut.model_validate(scenario)


@router.get("/aois/{aoi_id}/interventions/scenarios", response_model=list[InterventionScenarioOut])
def list_intervention_scenarios(
    aoi_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[InterventionScenarioOut]:
    _get_owned_aoi(db, aoi_id, current_user)
    rows = (
        db.query(InterventionScenario)
        .filter(InterventionScenario.aoi_id == aoi_id)
        .order_by(InterventionScenario.created_at.desc())
        .all()
    )
    return [InterventionScenarioOut.model_validate(r) for r in rows]


# ---------------------------------------------------------------------------
# Reports & Exports
# ---------------------------------------------------------------------------


@router.post("/aois/{aoi_id}/reports/generate", response_model=ReportOut, status_code=status.HTTP_201_CREATED)
def generate_report(
    aoi_id: str,
    payload: ReportGenerateIn,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current_user: User = Depends(get_current_user),
) -> ReportOut:
    _get_owned_aoi(db, aoi_id, current_user)
    try:
        rep = generate_aoi_report(
            db=db,
            settings=settings,
            aoi_id=aoi_id,
            title=payload.title,
            report_format=payload.report_format,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ReportOut.model_validate(rep)


@router.get("/aois/{aoi_id}/reports", response_model=list[ReportOut])
def list_reports(
    aoi_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ReportOut]:
    _get_owned_aoi(db, aoi_id, current_user)
    rows = (
        db.query(ReportRecord)
        .filter(ReportRecord.aoi_id == aoi_id)
        .order_by(ReportRecord.created_at.desc())
        .all()
    )
    return [ReportOut.model_validate(r) for r in rows]


@router.get("/reports/{report_id}/download")
def download_report(
    report_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rep = (
        db.query(ReportRecord)
        .join(AreaOfInterest, ReportRecord.aoi_id == AreaOfInterest.id)
        .join(Project, AreaOfInterest.project_id == Project.id)
        .filter(ReportRecord.id == report_id, Project.owner_id == current_user.id)
        .first()
    )
    if not rep:
        raise HTTPException(status_code=404, detail="Report not found")
    path = Path(rep.file_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Report artifact missing from storage")
    media_types = {
        "pdf": "application/pdf",
        "json": "application/json",
        "csv": "text/csv",
        "geojson": "application/geo+json",
    }
    return FileResponse(
        path=path,
        media_type=media_types.get(rep.report_format, "application/octet-stream"),
        filename=path.name,
    )
