"""Backend service orchestration: spatial grid creation, ingestion pipeline, ML, and exports."""

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

import pandas as pd
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.lib import colors
from shapely.geometry import shape
from sqlalchemy.orm import Session

from app.analytics.eda import apply_descriptive_clustering_and_anomalies, build_full_eda_report
from app.analytics.spatial import aggregate_bundle_to_dataframe, build_analysis_grid
from app.analytics.vulnerability import (
    VulnerabilityWeights,
    compute_vulnerability_indices,
    run_weight_sensitivity_analysis,
)
from app.core.config import Settings
from app.core.logging import get_logger
from app.db.models import (
    AreaOfInterest,
    DatasetRecord,
    GeographicIndicator,
    InterventionScenario,
    ModelVersion,
    PredictionRecord,
    ProcessingJob,
    ReportRecord,
    SpatialUnit,
)
from app.decisions.optimizer import InterventionCriteriaWeights, prioritize_interventions
from app.ingestion.base import ProviderRequest
from app.ingestion.pipeline import IngestionPipeline
from app.ml.engine import train_and_evaluate_model

logger = get_logger(__name__)


def create_aoi_with_grid(
    db: Session,
    project_id: str,
    name: str,
    geometry_geojson: dict[str, Any],
    grid_resolution_m: int,
) -> AreaOfInterest:
    """Create AreaOfInterest and persist deterministic UTM-aligned SpatialUnits."""
    geom = shape(geometry_geojson)
    min_lon, min_lat, max_lon, max_lat = geom.bounds
    utm_epsg, area_km2, cells = build_analysis_grid(geometry_geojson, resolution_m=grid_resolution_m)

    aoi = AreaOfInterest(
        project_id=project_id,
        name=name,
        geometry_geojson=geometry_geojson,
        min_lon=min_lon,
        min_lat=min_lat,
        max_lon=max_lon,
        max_lat=max_lat,
        utm_epsg=utm_epsg,
        grid_resolution_m=grid_resolution_m,
        area_km2=area_km2,
    )
    db.add(aoi)
    db.flush()

    for cell in cells:
        db.add(
            SpatialUnit(
                aoi_id=aoi.id,
                cell_code=cell.cell_code,
                unit_type="grid_cell",
                neighborhood_name=cell.neighborhood_name,
                geometry_geojson=cell.geometry_wgs84,
                centroid_lon=cell.centroid_lon,
                centroid_lat=cell.centroid_lat,
                area_km2=cell.area_km2,
            )
        )
    db.commit()
    db.refresh(aoi)
    return aoi


def execute_ingestion_and_analytics_job(
    db: Session,
    settings: Settings,
    job_id: str,
    aoi_id: str,
    params: dict[str, Any],
) -> None:
    """Run full multi-source ingestion, calibration, zonal aggregation, vulnerability, and clustering."""
    job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
    aoi = db.query(AreaOfInterest).filter(AreaOfInterest.id == aoi_id).first()
    if not job or not aoi:
        return

    try:
        job.status = "running"
        job.started_at = datetime.now(timezone.utc)
        job.progress_pct = 10
        db.commit()

        _, _, cells = build_analysis_grid(aoi.geometry_geojson, resolution_m=aoi.grid_resolution_m)
        req = ProviderRequest(
            aoi_id=aoi.id,
            bbox_wgs84=(aoi.min_lon, aoi.min_lat, aoi.max_lon, aoi.max_lat),
            start_date=pd.to_datetime(params["start_date"]).date(),
            end_date=pd.to_datetime(params["end_date"]).date(),
            target_utm_epsg=aoi.utm_epsg,
            data_mode=settings.terrasignal_data_mode,
        )

        pipeline = IngestionPipeline(settings)
        bundle = pipeline.run(
            req,
            iso3_country=params.get("iso3_country", "ESP"),
            pop_year=int(params.get("pop_year", 2020)),
        )
        job.progress_pct = 45
        db.commit()

        # Persist Dataset Provenance Records (replace previous records for identical source+dates)
        db.query(DatasetRecord).filter(DatasetRecord.aoi_id == aoi.id).delete()
        for prov in bundle.all_provenances:
            db.add(
                DatasetRecord(
                    aoi_id=aoi.id,
                    dataset_name=prov.dataset_name,
                    provider=prov.provider,
                    source_key=prov.source_key,
                    original_url=prov.original_url,
                    retrieval_timestamp=prov.retrieval_timestamp,
                    spatial_resolution=prov.spatial_resolution,
                    temporal_start=prov.temporal_start,
                    temporal_end=prov.temporal_end,
                    crs=prov.crs,
                    units=prov.units,
                    license_terms=prov.license_terms,
                    data_origin=prov.data_origin,
                    raw_file_path=prov.raw_file_path,
                    processed_file_path=prov.processed_file_path,
                    file_format=prov.file_format,
                    checksum_sha256=prov.checksum_sha256,
                    completeness_pct=prov.completeness_pct,
                    missing_pixel_pct=prov.missing_pixel_pct,
                    processing_history=prov.processing_history,
                    diagnostics=prov.diagnostics,
                )
            )
        db.flush()
        job.progress_pct = 65
        db.commit()

        df = aggregate_bundle_to_dataframe(
            bundle=bundle,
            cells=cells,
            utm_epsg=aoi.utm_epsg,
            data_origin=settings.terrasignal_data_mode,
        )
        df = compute_vulnerability_indices(df, VulnerabilityWeights())
        df = apply_descriptive_clustering_and_anomalies(
            df,
            n_clusters=int(params.get("n_clusters", 4)),
            clustering_method=params.get("clustering_method", "kmeans"),
        )
        job.progress_pct = 85
        db.commit()

        # Upsert GeographicIndicators mapped to SpatialUnit IDs
        units = db.query(SpatialUnit).filter(SpatialUnit.aoi_id == aoi.id).all()
        unit_by_code = {u.cell_code: u.id for u in units}
        db.query(GeographicIndicator).filter(GeographicIndicator.aoi_id == aoi.id).delete()

        indicator_objs: list[GeographicIndicator] = []
        for _, r in df.iterrows():
            unit_id = unit_by_code.get(r["cell_code"])
            if not unit_id:
                continue
            indicator_objs.append(
                GeographicIndicator(
                    aoi_id=aoi.id,
                    spatial_unit_id=unit_id,
                    observation_date=r["observation_date"],
                    season=r["season"],
                    data_origin=r["data_origin"],
                    lst_celsius=_none_if_nan(r["lst_celsius"]),
                    lst_valid_pixel_ratio=_none_if_nan(r["lst_valid_pixel_ratio"]),
                    air_temp_2m_celsius=_none_if_nan(r["air_temp_2m_celsius"]),
                    dewpoint_2m_celsius=_none_if_nan(r["dewpoint_2m_celsius"]),
                    relative_humidity_pct=_none_if_nan(r["relative_humidity_pct"]),
                    wind_speed_10m_ms=_none_if_nan(r["wind_speed_10m_ms"]),
                    solar_radiation_jm2=_none_if_nan(r["solar_radiation_jm2"]),
                    precipitation_mm=_none_if_nan(r["precipitation_mm"]),
                    ndvi_mean=_none_if_nan(r["ndvi_mean"]),
                    vegetation_coverage_pct=_none_if_nan(r["vegetation_coverage_pct"]),
                    population_count=_none_if_nan(r["population_count"]),
                    population_density_km2=_none_if_nan(r["population_density_km2"]),
                    building_footprint_ratio=_none_if_nan(r["building_footprint_ratio"]),
                    road_density_km_km2=_none_if_nan(r["road_density_km_km2"]),
                    green_space_ratio=_none_if_nan(r["green_space_ratio"]),
                    impervious_proxy_ratio=_none_if_nan(r["impervious_proxy_ratio"]),
                    heat_exposure_index=_none_if_nan(r["heat_exposure_index"]),
                    population_vulnerability_index=_none_if_nan(r["population_vulnerability_index"]),
                    environmental_sensitivity_index=_none_if_nan(r["environmental_sensitivity_index"]),
                    adaptation_potential_index=_none_if_nan(r["adaptation_potential_index"]),
                    composite_vulnerability_index=_none_if_nan(r["composite_vulnerability_index"]),
                    cluster_id=int(r["cluster_id"]),
                    is_anomaly=bool(r["is_anomaly"]),
                    anomaly_score=_none_if_nan(r["anomaly_score"]),
                )
            )
        db.bulk_save_objects(indicator_objs)

        job.status = "completed"
        job.progress_pct = 100
        job.completed_at = datetime.now(timezone.utc)
        job.result_summary = {
            "datasets_registered": len(bundle.all_provenances),
            "spatial_units": len(units),
            "indicator_rows": len(indicator_objs),
            "data_origin": settings.terrasignal_data_mode,
        }
        db.commit()
    except Exception as exc:
        logger.exception("Ingestion job %s failed", job_id)
        job.status = "failed"
        job.error_message = str(exc)
        job.completed_at = datetime.now(timezone.utc)
        db.commit()


def load_aoi_indicators_dataframe(db: Session, aoi_id: str) -> pd.DataFrame:
    """Load GeographicIndicators joined with SpatialUnit metadata into a clean DataFrame."""
    rows = (
        db.query(GeographicIndicator, SpatialUnit)
        .join(SpatialUnit, GeographicIndicator.spatial_unit_id == SpatialUnit.id)
        .filter(GeographicIndicator.aoi_id == aoi_id)
        .all()
    )
    if not rows:
        return pd.DataFrame()
    records = []
    for ind, unit in rows:
        records.append(
            {
                "indicator_id": ind.id,
                "spatial_unit_id": unit.id,
                "cell_code": unit.cell_code,
                "neighborhood_name": unit.neighborhood_name,
                "centroid_lon": unit.centroid_lon,
                "centroid_lat": unit.centroid_lat,
                "area_km2": unit.area_km2,
                "geometry_geojson": unit.geometry_geojson,
                "observation_date": ind.observation_date,
                "season": ind.season,
                "data_origin": ind.data_origin,
                "lst_celsius": ind.lst_celsius,
                "lst_valid_pixel_ratio": ind.lst_valid_pixel_ratio,
                "air_temp_2m_celsius": ind.air_temp_2m_celsius,
                "dewpoint_2m_celsius": ind.dewpoint_2m_celsius,
                "relative_humidity_pct": ind.relative_humidity_pct,
                "wind_speed_10m_ms": ind.wind_speed_10m_ms,
                "solar_radiation_jm2": ind.solar_radiation_jm2,
                "precipitation_mm": ind.precipitation_mm,
                "ndvi_mean": ind.ndvi_mean,
                "vegetation_coverage_pct": ind.vegetation_coverage_pct,
                "population_count": ind.population_count,
                "population_density_km2": ind.population_density_km2,
                "building_footprint_ratio": ind.building_footprint_ratio,
                "road_density_km_km2": ind.road_density_km_km2,
                "green_space_ratio": ind.green_space_ratio,
                "impervious_proxy_ratio": ind.impervious_proxy_ratio,
                "heat_exposure_index": ind.heat_exposure_index,
                "population_vulnerability_index": ind.population_vulnerability_index,
                "environmental_sensitivity_index": ind.environmental_sensitivity_index,
                "adaptation_potential_index": ind.adaptation_potential_index,
                "composite_vulnerability_index": ind.composite_vulnerability_index,
                "cluster_id": ind.cluster_id,
                "is_anomaly": ind.is_anomaly,
                "anomaly_score": ind.anomaly_score,
            }
        )
    return pd.DataFrame(records)


def recompute_aoi_vulnerability(
    db: Session,
    aoi_id: str,
    weights: VulnerabilityWeights,
) -> dict[str, Any]:
    """Recompute transparent vulnerability indices for persisted indicators under new weights."""
    df = load_aoi_indicators_dataframe(db, aoi_id)
    if df.empty:
        raise ValueError("No processed indicator records exist for this AOI yet.")

    updated = compute_vulnerability_indices(df, weights)
    by_id = {
        row["indicator_id"]: row
        for _, row in updated.iterrows()
    }
    inds = db.query(GeographicIndicator).filter(GeographicIndicator.aoi_id == aoi_id).all()
    for ind in inds:
        r = by_id.get(ind.id)
        if r is not None:
            ind.heat_exposure_index = float(r["heat_exposure_index"])
            ind.population_vulnerability_index = float(r["population_vulnerability_index"])
            ind.environmental_sensitivity_index = float(r["environmental_sensitivity_index"])
            ind.adaptation_potential_index = float(r["adaptation_potential_index"])
            ind.composite_vulnerability_index = float(r["composite_vulnerability_index"])
    db.commit()
    return run_weight_sensitivity_analysis(updated)


def train_aoi_model_and_persist(
    db: Session,
    settings: Settings,
    aoi_id: str,
    algorithm: str,
    task_type: str,
    target_column: str,
) -> ModelVersion:
    """Train ML model on AOI indicators, save artifact, and store ModelVersion + Predictions."""
    df = load_aoi_indicators_dataframe(db, aoi_id)
    if df.empty:
        raise ValueError("Run data ingestion before training a predictive model.")

    # Deactivate prior models of same task_type for this AOI
    db.query(ModelVersion).filter(
        ModelVersion.aoi_id == aoi_id,
        ModelVersion.task_type == task_type,
    ).update({"is_active": False})

    model_mv = ModelVersion(
        aoi_id=aoi_id,
        algorithm=algorithm,
        task_type=task_type,
        target_column=target_column,
        validation_strategy="pending",
        artifact_path="pending",
    )
    db.add(model_mv)
    db.flush()

    trained = train_and_evaluate_model(
        df=df,
        models_dir=settings.models_dir,
        model_id=model_mv.id,
        algorithm=algorithm,  # type: ignore[arg-type]
        task_type=task_type,  # type: ignore[arg-type]
        target_column=target_column,
    )

    model_mv.feature_columns = trained.feature_columns
    model_mv.validation_strategy = trained.validation_strategy
    model_mv.metrics = trained.metrics
    model_mv.baseline_metrics = trained.baseline_metrics
    model_mv.shap_summary = trained.shap_summary
    model_mv.limitations = trained.limitations
    model_mv.artifact_path = str(trained.artifact_path)
    model_mv.training_rows = trained.training_rows
    model_mv.validation_rows = trained.validation_rows
    model_mv.is_active = True

    units = db.query(SpatialUnit).filter(SpatialUnit.aoi_id == aoi_id).all()
    unit_by_code = {u.cell_code: u.id for u in units}
    pred_objs = []
    for _, r in trained.predictions_df.iterrows():
        u_id = unit_by_code.get(r["cell_code"])
        if not u_id:
            continue
        pred_objs.append(
            PredictionRecord(
                model_version_id=model_mv.id,
                spatial_unit_id=u_id,
                target_date=r["target_date"],
                predicted_value=float(r["predicted_value"]),
                observed_value=_none_if_nan(r["observed_value"]),
                residual_std=float(r["residual_std"]),
                lower_bound_95=float(r["lower_bound_95"]),
                upper_bound_95=float(r["upper_bound_95"]),
                top_shap_drivers=r["top_shap_drivers"],
            )
        )
    db.bulk_save_objects(pred_objs)
    db.commit()
    db.refresh(model_mv)
    return model_mv


def create_intervention_scenario(
    db: Session,
    aoi_id: str,
    name: str,
    intervention_type: str,
    weights: InterventionCriteriaWeights,
    budget_limit: float | None,
    unit_cost_assumption: float | None,
    top_n: int,
) -> InterventionScenario:
    df = load_aoi_indicators_dataframe(db, aoi_id)
    if df.empty:
        raise ValueError("Run data ingestion before running intervention optimization.")

    result = prioritize_interventions(
        df=df,
        intervention_type=intervention_type,  # type: ignore[arg-type]
        weights=weights,
        budget_limit=budget_limit,
        unit_cost_assumption=unit_cost_assumption,
        top_n=top_n,
    )
    norm_w = weights.normalized()
    scenario = InterventionScenario(
        aoi_id=aoi_id,
        name=name,
        intervention_type=intervention_type,
        budget_limit=budget_limit,
        unit_cost_assumption=unit_cost_assumption,
        weights={
            "heat_exposure": round(norm_w.heat_exposure, 4),
            "population_exposure": round(norm_w.population_exposure, 4),
            "vegetation_deficit": round(norm_w.vegetation_deficit, 4),
            "feasibility": round(norm_w.feasibility, 4),
        },
        ranked_results=result["ranked_results"],
        methodology_notes=f"{result['feasibility_basis']} {result['scientific_disclaimer']}",
    )
    db.add(scenario)
    db.commit()
    db.refresh(scenario)
    return scenario


def generate_aoi_report(
    db: Session,
    settings: Settings,
    aoi_id: str,
    title: str,
    report_format: str,
) -> ReportRecord:
    """Export analytical brief in PDF, JSON, CSV, or GeoJSON format."""
    aoi = db.query(AreaOfInterest).filter(AreaOfInterest.id == aoi_id).first()
    if not aoi:
        raise ValueError("AOI not found")

    df = load_aoi_indicators_dataframe(db, aoi_id)
    if df.empty:
        raise ValueError("No indicator data available to export.")

    eda = build_full_eda_report(df)
    datasets = db.query(DatasetRecord).filter(DatasetRecord.aoi_id == aoi_id).all()
    models = db.query(ModelVersion).filter(ModelVersion.aoi_id == aoi_id, ModelVersion.is_active.is_(True)).all()
    scenarios = (
        db.query(InterventionScenario)
        .filter(InterventionScenario.aoi_id == aoi_id)
        .order_by(InterventionScenario.created_at.desc())
        .limit(3)
        .all()
    )

    rep = ReportRecord(
        aoi_id=aoi_id,
        title=title,
        report_format=report_format,
        file_path="pending",
        summary_metadata={
            "aoi_name": aoi.name,
            "area_km2": aoi.area_km2,
            "utm_epsg": aoi.utm_epsg,
            "dataset_count": len(datasets),
            "row_count": int(len(df)),
            "data_origins": sorted(df["data_origin"].unique().tolist()),
        },
    )
    db.add(rep)
    db.flush()

    settings.reports_dir.mkdir(parents=True, exist_ok=True)
    out_path = settings.reports_dir / f"terrasignal_{rep.id}.{report_format}"

    if report_format == "csv":
        export_df = df.drop(columns=["geometry_geojson"], errors="ignore")
        export_df.to_csv(out_path, index=False)
    elif report_format == "geojson":
        latest_date = df["observation_date"].max()
        latest = df[df["observation_date"] == latest_date]
        features = []
        for _, r in latest.iterrows():
            props = {
                k: (str(v) if hasattr(v, "isoformat") else v)
                for k, v in r.items()
                if k != "geometry_geojson"
            }
            features.append(
                {"type": "Feature", "properties": props, "geometry": r["geometry_geojson"]}
            )
        out_path.write_text(
            json.dumps({"type": "FeatureCollection", "features": features}, indent=2),
            encoding="utf-8",
        )
    elif report_format == "json":
        payload = {
            "report_id": rep.id,
            "title": title,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "aoi": {"id": aoi.id, "name": aoi.name, "area_km2": aoi.area_km2, "utm_epsg": aoi.utm_epsg},
            "eda": eda,
            "datasets": [
                {
                    "dataset_name": d.dataset_name,
                    "provider": d.provider,
                    "data_origin": d.data_origin,
                    "crs": d.crs,
                    "units": d.units,
                    "completeness_pct": d.completeness_pct,
                }
                for d in datasets
            ],
            "models": [
                {
                    "algorithm": m.algorithm,
                    "task_type": m.task_type,
                    "validation_strategy": m.validation_strategy,
                    "metrics": m.metrics,
                    "baseline_metrics": m.baseline_metrics,
                }
                for m in models
            ],
            "top_scenarios": [
                {
                    "name": s.name,
                    "intervention_type": s.intervention_type,
                    "top_cells": s.ranked_results[:5],
                }
                for s in scenarios
            ],
        }
        out_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    else:
        _render_pdf_report(out_path, title, aoi, df, eda, datasets, models, scenarios)

    rep.file_path = str(out_path)
    db.commit()
    db.refresh(rep)
    return rep


def _render_pdf_report(
    out_path: Path,
    title: str,
    aoi: AreaOfInterest,
    df: pd.DataFrame,
    eda: dict[str, Any],
    datasets: list[DatasetRecord],
    models: list[ModelVersion],
    scenarios: list[InterventionScenario],
) -> None:
    doc = SimpleDocTemplate(str(out_path), pagesize=letter)
    styles = getSampleStyleSheet()
    story = []

    story.append(Paragraph(f"<b>{title}</b>", styles["Title"]))
    story.append(
        Paragraph(
            f"AOI: {aoi.name} | Area: {aoi.area_km2} km² | UTM: EPSG:{aoi.utm_epsg} | "
            f"Data Origins: {', '.join(sorted(df['data_origin'].unique()))}",
            styles["Normal"],
        )
    )
    story.append(Spacer(1, 12))

    # Population exposure table
    story.append(Paragraph("<b>1. Population Exposure by Heat Exposure Band</b>", styles["Heading2"]))
    pop_exp = eda["population_exposure"]
    table_data = [["Risk Band", "Cells", "Population Exposed", "Share (%)", "Mean LST (°C)"]]
    for b in pop_exp["bands"]:
        table_data.append(
            [
                b["risk_band"],
                str(b["cell_count"]),
                f"{int(b['population_exposed']):,}",
                f"{b['population_share_pct']}%",
                str(b["mean_lst_c"] if b["mean_lst_c"] is not None else "N/A"),
            ]
        )
    tbl = Table(table_data, hAlign="LEFT")
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
            ]
        )
    )
    story.append(tbl)
    story.append(Spacer(1, 12))

    # Correlations
    story.append(Paragraph("<b>2. Surface Temperature Driver Correlations (Non-Causal)</b>", styles["Heading2"]))
    corr_rows = [["Driver", "Pearson r", "Spearman rho", "N"]]
    for c in eda["correlation_analysis"]["correlations"]:
        corr_rows.append([c["driver"], str(c["pearson_r"]), str(c["spearman_rho"]), str(c["sample_n"])])
    ctbl = Table(corr_rows, hAlign="LEFT")
    ctbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
            ]
        )
    )
    story.append(ctbl)
    story.append(Spacer(1, 8))
    story.append(Paragraph(eda["correlation_analysis"]["scientific_caveat"], styles["Italic"]))
    story.append(Spacer(1, 12))

    # Models
    story.append(Paragraph("<b>3. Predictive Model Validation Summary</b>", styles["Heading2"]))
    if models:
        for m in models:
            story.append(
                Paragraph(
                    f"Model: {m.algorithm} ({m.task_type}) | Validation: {m.validation_strategy} | "
                    f"Metrics: {json.dumps(m.metrics)}",
                    styles["Normal"],
                )
            )
    else:
        story.append(Paragraph("No trained predictive models registered for this AOI yet.", styles["Normal"]))
    story.append(Spacer(1, 12))

    # Provenance
    story.append(Paragraph("<b>4. Data Provenance & Scientific Uncertainties</b>", styles["Heading2"]))
    for ds in datasets[:8]:
        story.append(
            Paragraph(
                f"• {ds.dataset_name} ({ds.provider}) [{ds.data_origin}] — CRS: {ds.crs}, "
                f"Units: {ds.units}, Completeness: {ds.completeness_pct}%",
                styles["Normal"],
            )
        )
    story.append(Spacer(1, 8))
    for note in eda["uncertainty_and_coverage"]["known_uncertainties"]:
        story.append(Paragraph(f"• {note}", styles["Normal"]))

    if scenarios:
        story.append(Spacer(1, 12))
        story.append(Paragraph("<b>5. Top Adaptation Priorities (Latest Scenario)</b>", styles["Heading2"]))
        sc = scenarios[0]
        story.append(Paragraph(f"Scenario: {sc.name} ({sc.intervention_type})", styles["Normal"]))
        for item in sc.ranked_results[:5]:
            story.append(
                Paragraph(
                    f"#{item['rank']} {item['cell_code']} ({item['neighborhood_name']}) — "
                    f"Priority: {item['priority_score']} | {item['explanation']}",
                    styles["Normal"],
                )
            )

    doc.build(story)


def _none_if_nan(val: Any) -> float | None:
    if val is None or pd.isna(val):
        return None
    return float(val)
