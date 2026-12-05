"""Normalized relational & PostGIS spatial schema for TerraSignal."""

import json
import uuid
from datetime import date, datetime, timezone
from typing import Any

from geoalchemy2 import Geometry
from shapely import wkt
from shapely.geometry import mapping, shape
from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from app.db.session import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


class PortablePolygon(TypeDecorator):
    """Uses PostGIS Geometry(POLYGON, 4326) on PostgreSQL and GeoJSON Text on SQLite."""

    impl = Text
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(Geometry(geometry_type="POLYGON", srid=4326))
        return dialect.type_descriptor(Text())

    def process_bind_param(self, value: Any, dialect):
        if value is None:
            return None
        if isinstance(value, dict):
            geom = shape(value)
            if dialect.name == "postgresql":
                return f"SRID=4326;{geom.wkt}"
            return json.dumps(value)
        if isinstance(value, str):
            if dialect.name == "postgresql":
                if value.strip().startswith("{"):
                    geom = shape(json.loads(value))
                    return f"SRID=4326;{geom.wkt}"
                return value if value.startswith("SRID=") else f"SRID=4326;{value}"
            if value.strip().startswith("{"):
                return value
            geom = wkt.loads(value.replace("SRID=4326;", ""))
            return json.dumps(mapping(geom))
        if hasattr(value, "geom_type"):
            if dialect.name == "postgresql":
                return f"SRID=4326;{value.wkt}"
            return json.dumps(mapping(value))
        return str(value)

    def process_result_value(self, value: Any, dialect):
        if value is None:
            return None
        if isinstance(value, dict):
            return value
        if isinstance(value, str):
            if value.strip().startswith("{"):
                return json.loads(value)
            cleaned = value.replace("SRID=4326;", "")
            return mapping(wkt.loads(cleaned))
        # GeoAlchemy2 WKBElement
        from geoalchemy2.shape import to_shape

        return mapping(to_shape(value))


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="analyst", nullable=False)
    organization: Mapped[str] = mapped_column(String(160), default="Independent Research")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    projects: Mapped[list["Project"]] = relationship(
        back_populates="owner", cascade="all, delete-orphan"
    )


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    city_or_region: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    owner: Mapped["User"] = relationship(back_populates="projects")
    aois: Mapped[list["AreaOfInterest"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class AreaOfInterest(Base):
    __tablename__ = "areas_of_interest"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    geometry_geojson: Mapped[dict[str, Any]] = mapped_column(PortablePolygon, nullable=False)
    min_lon: Mapped[float] = mapped_column(Float, nullable=False)
    min_lat: Mapped[float] = mapped_column(Float, nullable=False)
    max_lon: Mapped[float] = mapped_column(Float, nullable=False)
    max_lat: Mapped[float] = mapped_column(Float, nullable=False)
    utm_epsg: Mapped[int] = mapped_column(Integer, nullable=False)
    grid_resolution_m: Mapped[int] = mapped_column(Integer, default=250, nullable=False)
    area_km2: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    project: Mapped["Project"] = relationship(back_populates="aois")
    datasets: Mapped[list["DatasetRecord"]] = relationship(
        back_populates="aoi", cascade="all, delete-orphan"
    )
    spatial_units: Mapped[list["SpatialUnit"]] = relationship(
        back_populates="aoi", cascade="all, delete-orphan"
    )
    jobs: Mapped[list["ProcessingJob"]] = relationship(
        back_populates="aoi", cascade="all, delete-orphan"
    )


class DatasetRecord(Base):
    """Complete provenance registry for every acquired and processed dataset."""

    __tablename__ = "dataset_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    aoi_id: Mapped[str] = mapped_column(
        ForeignKey("areas_of_interest.id", ondelete="CASCADE"), index=True
    )
    dataset_name: Mapped[str] = mapped_column(String(160), nullable=False)
    provider: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    source_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    original_url: Mapped[str] = mapped_column(String(512), nullable=False)
    retrieval_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    spatial_resolution: Mapped[str] = mapped_column(String(64), nullable=False)
    temporal_start: Mapped[date] = mapped_column(Date, nullable=False)
    temporal_end: Mapped[date] = mapped_column(Date, nullable=False)
    crs: Mapped[str] = mapped_column(String(64), nullable=False)
    units: Mapped[str] = mapped_column(String(64), nullable=False)
    license_terms: Mapped[str] = mapped_column(String(256), nullable=False)
    data_origin: Mapped[str] = mapped_column(String(32), nullable=False)  # live_api | sample_pilot
    raw_file_path: Mapped[str] = mapped_column(String(512), default="")
    processed_file_path: Mapped[str] = mapped_column(String(512), default="")
    file_format: Mapped[str] = mapped_column(String(32), nullable=False)
    checksum_sha256: Mapped[str] = mapped_column(String(64), default="")
    completeness_pct: Mapped[float] = mapped_column(Float, default=100.0)
    missing_pixel_pct: Mapped[float] = mapped_column(Float, default=0.0)
    processing_history: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    diagnostics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    aoi: Mapped["AreaOfInterest"] = relationship(back_populates="datasets")


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    aoi_id: Mapped[str] = mapped_column(
        ForeignKey("areas_of_interest.id", ondelete="CASCADE"), index=True
    )
    job_type: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued", index=True)
    progress_pct: Mapped[int] = mapped_column(Integer, default=0)
    parameters: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    result_summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error_message: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    aoi: Mapped["AreaOfInterest"] = relationship(back_populates="jobs")


class SpatialUnit(Base):
    __tablename__ = "spatial_units"
    __table_args__ = (UniqueConstraint("aoi_id", "cell_code", name="uq_aoi_cell_code"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    aoi_id: Mapped[str] = mapped_column(
        ForeignKey("areas_of_interest.id", ondelete="CASCADE"), index=True
    )
    cell_code: Mapped[str] = mapped_column(String(64), nullable=False)
    unit_type: Mapped[str] = mapped_column(String(32), default="grid_cell")
    neighborhood_name: Mapped[str] = mapped_column(String(120), default="")
    geometry_geojson: Mapped[dict[str, Any]] = mapped_column(PortablePolygon, nullable=False)
    centroid_lon: Mapped[float] = mapped_column(Float, nullable=False)
    centroid_lat: Mapped[float] = mapped_column(Float, nullable=False)
    area_km2: Mapped[float] = mapped_column(Float, nullable=False)

    aoi: Mapped["AreaOfInterest"] = relationship(back_populates="spatial_units")
    indicators: Mapped[list["GeographicIndicator"]] = relationship(
        back_populates="spatial_unit", cascade="all, delete-orphan"
    )


class GeographicIndicator(Base):
    """Per-cell, per-date physical observations and transparent composite indices."""

    __tablename__ = "geographic_indicators"
    __table_args__ = (
        Index("ix_geo_ind_aoi_date", "aoi_id", "observation_date"),
        UniqueConstraint("spatial_unit_id", "observation_date", name="uq_unit_obs_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    aoi_id: Mapped[str] = mapped_column(
        ForeignKey("areas_of_interest.id", ondelete="CASCADE"), index=True
    )
    spatial_unit_id: Mapped[str] = mapped_column(
        ForeignKey("spatial_units.id", ondelete="CASCADE"), index=True
    )
    observation_date: Mapped[date] = mapped_column(Date, nullable=False)
    season: Mapped[str] = mapped_column(String(16), nullable=False)
    data_origin: Mapped[str] = mapped_column(String(32), nullable=False)

    # Physical / Remote sensing observations
    lst_celsius: Mapped[float | None] = mapped_column(Float, nullable=True)
    lst_valid_pixel_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    air_temp_2m_celsius: Mapped[float | None] = mapped_column(Float, nullable=True)
    dewpoint_2m_celsius: Mapped[float | None] = mapped_column(Float, nullable=True)
    relative_humidity_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    wind_speed_10m_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    solar_radiation_jm2: Mapped[float | None] = mapped_column(Float, nullable=True)
    precipitation_mm: Mapped[float | None] = mapped_column(Float, nullable=True)
    ndvi_mean: Mapped[float | None] = mapped_column(Float, nullable=True)
    vegetation_coverage_pct: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Population & Urban morphology
    population_count: Mapped[float | None] = mapped_column(Float, nullable=True)
    population_density_km2: Mapped[float | None] = mapped_column(Float, nullable=True)
    building_footprint_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    road_density_km_km2: Mapped[float | None] = mapped_column(Float, nullable=True)
    green_space_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    impervious_proxy_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Distinct analytical sub-indices (0-1)
    heat_exposure_index: Mapped[float | None] = mapped_column(Float, nullable=True)
    population_vulnerability_index: Mapped[float | None] = mapped_column(Float, nullable=True)
    environmental_sensitivity_index: Mapped[float | None] = mapped_column(Float, nullable=True)
    adaptation_potential_index: Mapped[float | None] = mapped_column(Float, nullable=True)
    composite_vulnerability_index: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Unsupervised cluster & anomaly tags (descriptive analytics)
    cluster_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_anomaly: Mapped[bool] = mapped_column(Boolean, default=False)
    anomaly_score: Mapped[float | None] = mapped_column(Float, nullable=True)

    spatial_unit: Mapped["SpatialUnit"] = relationship(back_populates="indicators")


class ModelVersion(Base):
    __tablename__ = "model_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    aoi_id: Mapped[str] = mapped_column(
        ForeignKey("areas_of_interest.id", ondelete="CASCADE"), index=True
    )
    algorithm: Mapped[str] = mapped_column(String(64), nullable=False)
    task_type: Mapped[str] = mapped_column(String(32), default="regression")
    target_column: Mapped[str] = mapped_column(String(64), default="lst_celsius")
    feature_columns: Mapped[list[str]] = mapped_column(JSON, default=list)
    validation_strategy: Mapped[str] = mapped_column(String(128), nullable=False)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    baseline_metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    shap_summary: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    limitations: Mapped[list[str]] = mapped_column(JSON, default=list)
    artifact_path: Mapped[str] = mapped_column(String(512), nullable=False)
    training_rows: Mapped[int] = mapped_column(Integer, default=0)
    validation_rows: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    predictions: Mapped[list["PredictionRecord"]] = relationship(
        back_populates="model_version", cascade="all, delete-orphan"
    )


class PredictionRecord(Base):
    __tablename__ = "predictions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    model_version_id: Mapped[str] = mapped_column(
        ForeignKey("model_versions.id", ondelete="CASCADE"), index=True
    )
    spatial_unit_id: Mapped[str] = mapped_column(
        ForeignKey("spatial_units.id", ondelete="CASCADE"), index=True
    )
    target_date: Mapped[date] = mapped_column(Date, nullable=False)
    predicted_value: Mapped[float] = mapped_column(Float, nullable=False)
    observed_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    residual_std: Mapped[float] = mapped_column(Float, nullable=False)
    lower_bound_95: Mapped[float] = mapped_column(Float, nullable=False)
    upper_bound_95: Mapped[float] = mapped_column(Float, nullable=False)
    top_shap_drivers: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    model_version: Mapped["ModelVersion"] = relationship(back_populates="predictions")


class InterventionScenario(Base):
    __tablename__ = "intervention_scenarios"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    aoi_id: Mapped[str] = mapped_column(
        ForeignKey("areas_of_interest.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    intervention_type: Mapped[str] = mapped_column(String(64), nullable=False)
    budget_limit: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit_cost_assumption: Mapped[float | None] = mapped_column(Float, nullable=True)
    weights: Mapped[dict[str, float]] = mapped_column(JSON, default=dict)
    ranked_results: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    methodology_notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class ReportRecord(Base):
    __tablename__ = "reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    aoi_id: Mapped[str] = mapped_column(
        ForeignKey("areas_of_interest.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    report_format: Mapped[str] = mapped_column(String(16), nullable=False)  # pdf | json | csv | geojson
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    summary_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
