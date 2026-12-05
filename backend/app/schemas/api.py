"""Pydantic v2 request and response schemas for TerraSignal API."""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from shapely.geometry import shape


class UserRegister(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=128)
    organization: str = Field(default="Urban Climate Lab", max_length=160)


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    email: str
    full_name: str
    role: str
    organization: str
    created_at: datetime


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class ProjectCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=2000)
    city_or_region: str = Field(default="", max_length=120)


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    description: str
    city_or_region: str
    created_at: datetime
    updated_at: datetime


class AOICreate(BaseModel):
    project_id: str
    name: str = Field(min_length=2, max_length=160)
    geometry_geojson: dict[str, Any]
    grid_resolution_m: int = Field(default=250, ge=100, le=2000)

    @field_validator("geometry_geojson")
    @classmethod
    def validate_polygon_geojson(cls, value: dict[str, Any]) -> dict[str, Any]:
        if value.get("type") not in ("Polygon", "MultiPolygon"):
            raise ValueError("AOI geometry must be a GeoJSON Polygon or MultiPolygon")
        geom = shape(value)
        if not geom.is_valid or geom.is_empty:
            raise ValueError("AOI geometry is invalid or empty")
        min_lon, min_lat, max_lon, max_lat = geom.bounds
        if not (-180 <= min_lon <= 180 and -90 <= min_lat <= 90):
            raise ValueError("AOI coordinates must be valid WGS84 lon/lat")
        if (max_lon - min_lon) > 1.0 or (max_lat - min_lat) > 1.0:
            raise ValueError("AOI bounding box exceeds 1.0° pilot safety limit; choose a focused urban region.")
        return value


class AOIOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    project_id: str
    name: str
    geometry_geojson: dict[str, Any]
    min_lon: float
    min_lat: float
    max_lon: float
    max_lat: float
    utm_epsg: int
    grid_resolution_m: int
    area_km2: float
    created_at: datetime


class IngestRequest(BaseModel):
    start_date: date = date(2024, 4, 1)
    end_date: date = date(2025, 8, 31)
    iso3_country: str = Field(default="ESP", min_length=3, max_length=3)
    pop_year: int = Field(default=2020, ge=2000, le=2030)
    clustering_method: Literal["kmeans", "dbscan"] = "kmeans"
    n_clusters: int = Field(default=4, ge=2, le=8)

    @field_validator("end_date")
    @classmethod
    def check_dates(cls, end_d: date, info) -> date:
        start_d = info.data.get("start_date")
        if start_d and end_d < start_d:
            raise ValueError("end_date must be on or after start_date")
        return end_d


class ProcessingJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    aoi_id: str
    job_type: str
    status: str
    progress_pct: int
    parameters: dict[str, Any]
    result_summary: dict[str, Any]
    error_message: str
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class DatasetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    aoi_id: str
    dataset_name: str
    provider: str
    source_key: str
    original_url: str
    retrieval_timestamp: datetime
    spatial_resolution: str
    temporal_start: date
    temporal_end: date
    crs: str
    units: str
    license_terms: str
    data_origin: str
    file_format: str
    checksum_sha256: str
    completeness_pct: float
    missing_pixel_pct: float
    processing_history: list[dict[str, Any]]
    diagnostics: dict[str, Any]


class VulnerabilityWeightsIn(BaseModel):
    heat_exposure: float = Field(default=0.40, ge=0.0, le=1.0)
    population_vulnerability: float = Field(default=0.35, ge=0.0, le=1.0)
    environmental_sensitivity: float = Field(default=0.25, ge=0.0, le=1.0)


class MLTrainIn(BaseModel):
    algorithm: Literal["random_forest", "lightgbm", "xgboost"] = "random_forest"
    task_type: Literal["regression", "classification"] = "regression"
    target_column: Literal["lst_celsius"] = "lst_celsius"


class ModelVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    aoi_id: str
    algorithm: str
    task_type: str
    target_column: str
    feature_columns: list[str]
    validation_strategy: str
    metrics: dict[str, Any]
    baseline_metrics: dict[str, Any]
    shap_summary: list[dict[str, Any]]
    limitations: list[str]
    training_rows: int
    validation_rows: int
    is_active: bool
    created_at: datetime


class InterventionOptimizeIn(BaseModel):
    name: str = Field(default="Priority Adaptation Plan", min_length=2, max_length=160)
    intervention_type: Literal[
        "urban_tree_planting",
        "green_corridors",
        "park_development",
        "shaded_public_spaces",
        "cool_surfaces",
    ]
    heat_exposure_weight: float = Field(default=0.35, ge=0.0, le=1.0)
    population_exposure_weight: float = Field(default=0.30, ge=0.0, le=1.0)
    vegetation_deficit_weight: float = Field(default=0.20, ge=0.0, le=1.0)
    feasibility_weight: float = Field(default=0.15, ge=0.0, le=1.0)
    budget_limit: float | None = Field(default=None, gt=0)
    unit_cost_assumption: float | None = Field(default=None, gt=0)
    top_n: int = Field(default=20, ge=5, le=100)


class InterventionScenarioOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    aoi_id: str
    name: str
    intervention_type: str
    budget_limit: float | None
    unit_cost_assumption: float | None
    weights: dict[str, float]
    ranked_results: list[dict[str, Any]]
    methodology_notes: str
    created_at: datetime


class ReportGenerateIn(BaseModel):
    title: str = Field(default="TerraSignal Urban Heat & Adaptation Intelligence Brief", max_length=200)
    report_format: Literal["pdf", "json", "csv", "geojson"] = "pdf"


class ReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    aoi_id: str
    title: str
    report_format: str
    summary_metadata: dict[str, Any]
    created_at: datetime
