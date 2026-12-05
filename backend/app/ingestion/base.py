"""Base contracts, validation helpers, and provenance tracking for data ingestion."""

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any, Literal

import geopandas as gpd
import numpy as np
import rasterio
import xarray as xr
from pyproj import CRS


class IngestionError(Exception):
    """Base error for data acquisition and validation failures."""


class CredentialsRequiredError(IngestionError):
    """Raised in live_api mode when required external provider credentials are missing."""

    def __init__(self, provider: str, missing_vars: list[str], instructions: str) -> None:
        self.provider = provider
        self.missing_vars = missing_vars
        self.instructions = instructions
        super().__init__(
            f"{provider} credentials missing ({', '.join(missing_vars)}). {instructions}"
        )


class UpstreamUnavailableError(IngestionError):
    """Raised when an external provider endpoint fails or returns invalid data."""


class DataValidationError(IngestionError):
    """Raised when a downloaded or uploaded dataset fails format, CRS, or schema validation."""


@dataclass(frozen=True)
class ProviderRequest:
    aoi_id: str
    bbox_wgs84: tuple[float, float, float, float]  # (min_lon, min_lat, max_lon, max_lat)
    start_date: date
    end_date: date
    target_utm_epsg: int
    data_mode: Literal["live_api", "sample_pilot"]


@dataclass
class DataProvenance:
    dataset_name: str
    provider: str
    source_key: str
    original_url: str
    spatial_resolution: str
    temporal_start: date
    temporal_end: date
    crs: str
    units: str
    license_terms: str
    data_origin: Literal["live_api", "sample_pilot"]
    file_format: str
    raw_file_path: str
    processed_file_path: str
    checksum_sha256: str
    completeness_pct: float
    missing_pixel_pct: float
    retrieval_timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    processing_history: list[dict[str, Any]] = field(default_factory=list)
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def add_step(self, step: str, details: str) -> None:
        self.processing_history.append(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "step": step,
                "details": details,
            }
        )


def compute_sha256(file_path: Path) -> str:
    """Compute SHA-256 digest for file provenance verification."""
    hasher = hashlib.sha256()
    with file_path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def validate_geotiff(path: Path) -> dict[str, Any]:
    """Validate GeoTIFF readability, CRS presence, dimensions, and nodata diagnostics."""
    if not path.exists() or path.stat().st_size == 0:
        raise DataValidationError(f"GeoTIFF missing or empty: {path}")
    try:
        with rasterio.open(path) as src:
            if src.crs is None:
                raise DataValidationError(f"GeoTIFF lacks CRS definition: {path}")
            CRS.from_user_input(src.crs)
            arr = src.read(1, masked=True)
            total_pixels = int(arr.size)
            if total_pixels == 0:
                raise DataValidationError(f"GeoTIFF has zero pixels: {path}")
            masked_count = int(np.ma.count_masked(arr))
            nan_count = int(np.isnan(arr.data).sum()) if np.issubdtype(arr.dtype, np.floating) else 0
            missing = min(total_pixels, masked_count + nan_count)
            missing_pct = round((missing / total_pixels) * 100.0, 2)
            return {
                "width": src.width,
                "height": src.height,
                "bands": src.count,
                "crs": src.crs.to_string(),
                "nodata": src.nodata,
                "total_pixels": total_pixels,
                "missing_pixels": missing,
                "missing_pixel_pct": missing_pct,
                "completeness_pct": round(100.0 - missing_pct, 2),
            }
    except DataValidationError:
        raise
    except Exception as exc:
        raise DataValidationError(f"Invalid GeoTIFF {path}: {exc}") from exc


def validate_netcdf(path: Path, required_vars: list[str]) -> dict[str, Any]:
    """Validate NetCDF file structure, required variables, and missing-value ratio."""
    if not path.exists() or path.stat().st_size == 0:
        raise DataValidationError(f"NetCDF missing or empty: {path}")
    try:
        with xr.open_dataset(path) as ds:
            missing_vars = [v for v in required_vars if v not in ds.data_vars]
            if missing_vars:
                raise DataValidationError(
                    f"NetCDF {path} missing required variables: {missing_vars}"
                )
            total = 0
            nans = 0
            for var in required_vars:
                vals = ds[var].values
                total += int(vals.size)
                nans += int(np.isnan(vals).sum())
            missing_pct = round((nans / max(total, 1)) * 100.0, 2)
            return {
                "variables": list(ds.data_vars),
                "dims": {k: int(v) for k, v in ds.sizes.items()},
                "missing_pct": missing_pct,
                "completeness_pct": round(100.0 - missing_pct, 2),
            }
    except DataValidationError:
        raise
    except Exception as exc:
        raise DataValidationError(f"Invalid NetCDF {path}: {exc}") from exc


def validate_geojson(path: Path) -> dict[str, Any]:
    """Validate GeoJSON structure, geometry validity, and duplicate feature IDs."""
    if not path.exists() or path.stat().st_size == 0:
        raise DataValidationError(f"GeoJSON missing or empty: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if raw.get("type") != "FeatureCollection":
            raise DataValidationError(f"Expected GeoJSON FeatureCollection in {path}")
        gdf = gpd.read_file(path)
        invalid_geom_count = int((~gdf.geometry.is_valid).sum()) if len(gdf) > 0 else 0
        duplicate_ids = 0
        if "osm_id" in gdf.columns:
            duplicate_ids = int(gdf["osm_id"].duplicated().sum())
        return {
            "feature_count": int(len(gdf)),
            "crs": gdf.crs.to_string() if gdf.crs else "EPSG:4326",
            "invalid_geometries": invalid_geom_count,
            "duplicate_ids": duplicate_ids,
        }
    except DataValidationError:
        raise
    except Exception as exc:
        raise DataValidationError(f"Invalid GeoJSON {path}: {exc}") from exc
