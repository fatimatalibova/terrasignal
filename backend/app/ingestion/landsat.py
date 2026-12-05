"""USGS Landsat Collection 2 Level-2 ingestion, QA_PIXEL masking, and physical scaling."""

from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pystac_client
import planetary_computer
import rasterio
from rasterio.windows import from_bounds
from rasterio.warp import transform_bounds

from app.core.config import Settings
from app.core.logging import get_logger
from app.ingestion.base import (
    CredentialsRequiredError,
    DataProvenance,
    ProviderRequest,
    UpstreamUnavailableError,
    compute_sha256,
    validate_geotiff,
)

logger = get_logger(__name__)

# Official USGS Landsat Collection 2 Level-2 scaling constants
# https://www.usgs.gov/landsat-missions/landsat-collection-2-surface-temperature
LST_SCALE_FACTOR = 0.00341802
LST_ADD_OFFSET_K = 149.0
KELVIN_TO_CELSIUS = 273.15
SR_SCALE_FACTOR = 0.0000275
SR_ADD_OFFSET = -0.2

# QA_PIXEL bit positions to mask out (Fill=0, DilatedCloud=1, Cirrus=2, Cloud=3, Shadow=4, Snow=5)
QA_MASK_BITS = (0, 1, 2, 3, 4, 5)


def build_qa_clear_mask(qa_pixel: np.ndarray, mask_water: bool = False) -> np.ndarray:
    """Return boolean mask where True indicates clear, valid Landsat C2 L2 pixels."""
    mask_value = 0
    for bit in QA_MASK_BITS:
        mask_value |= 1 << bit
    if mask_water:
        mask_value |= 1 << 7
    return (qa_pixel & mask_value) == 0


def scale_landsat_lst_celsius(
    st_dn: np.ndarray,
    qa_pixel: np.ndarray | None = None,
    nodata_dn: int = 0,
) -> np.ndarray:
    """Convert raw uint16 ST_B10 digital numbers to physical Land Surface Temperature (°C)."""
    valid = st_dn != nodata_dn
    if qa_pixel is not None:
        valid &= build_qa_clear_mask(qa_pixel)
    kelvin = st_dn.astype(np.float32) * LST_SCALE_FACTOR + LST_ADD_OFFSET_K
    celsius = kelvin - KELVIN_TO_CELSIUS
    # Physical sanity clamp (-60°C to +85°C for terrestrial urban/land surfaces)
    valid &= (celsius >= -60.0) & (celsius <= 85.0)
    return np.where(valid, celsius, np.nan).astype(np.float32)


def scale_landsat_surface_reflectance(
    sr_dn: np.ndarray,
    qa_pixel: np.ndarray | None = None,
    nodata_dn: int = 0,
) -> np.ndarray:
    """Convert raw uint16 SR bands to physical Surface Reflectance [0.0, 1.0]."""
    valid = sr_dn != nodata_dn
    if qa_pixel is not None:
        valid &= build_qa_clear_mask(qa_pixel)
    sr = sr_dn.astype(np.float32) * SR_SCALE_FACTOR + SR_ADD_OFFSET
    valid &= (sr >= 0.0) & (sr <= 1.0)
    return np.where(valid, sr, np.nan).astype(np.float32)


class LandsatC2L2Ingestor:
    """Ingests USGS Landsat Collection 2 Level-2 thermal & surface reflectance bands."""

    PROVIDER = "USGS / Microsoft Planetary Computer STAC"
    URL = "https://www.usgs.gov/landsat-missions/landsat-collection-2-surface-temperature"
    STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"
    LICENSE = "USGS Public Domain (No Restrictions)"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def ingest(
        self,
        req: ProviderRequest,
        scene_dates: list[date],
    ) -> list[tuple[date, Path, DataProvenance]]:
        raw_dir = self.settings.raw_dir / "landsat_c2_l2" / req.aoi_id
        proc_dir = self.settings.processed_dir / "landsat_c2_l2" / req.aoi_id
        raw_dir.mkdir(parents=True, exist_ok=True)
        proc_dir.mkdir(parents=True, exist_ok=True)

        if req.data_mode == "live_api":
            return self._ingest_live_stac(req, raw_dir, proc_dir)

        # sample_pilot mode: files are generated as raw uint16 DN + QA_PIXEL GeoTIFFs
        # and then processed through the exact same scaling & QA masking pipeline.
        results: list[tuple[date, Path, DataProvenance]] = []
        for obs_date in scene_dates:
            st_raw = raw_dir / f"landsat_{obs_date.isoformat()}_ST_B10.tif"
            qa_raw = raw_dir / f"landsat_{obs_date.isoformat()}_QA_PIXEL.tif"
            if not st_raw.exists() or not qa_raw.exists():
                raise UpstreamUnavailableError(
                    f"Sample pilot raw Landsat files not initialized for {obs_date}"
                )
            proc_path, prov = self._process_scene_files(
                st_raw=st_raw,
                qa_raw=qa_raw,
                proc_dir=proc_dir,
                obs_date=obs_date,
                data_origin="sample_pilot",
                original_url=self.URL,
            )
            results.append((obs_date, proc_path, prov))
        return results

    def _ingest_live_stac(
        self,
        req: ProviderRequest,
        raw_dir: Path,
        proc_dir: Path,
    ) -> list[tuple[date, Path, DataProvenance]]:
        if not self.settings.usgs_m2m_token and not self.settings.planetary_computer_api_key:
            raise CredentialsRequiredError(
                provider="USGS Landsat / Planetary Computer",
                missing_vars=["USGS_M2M_TOKEN or PLANETARY_COMPUTER_API_KEY"],
                instructions=(
                    "Register for USGS ERS/M2M at https://ers.cr.usgs.gov/ or configure "
                    "PLANETARY_COMPUTER_API_KEY in .env, or set TERRASIGNAL_DATA_MODE=sample_pilot."
                ),
            )
        try:
            catalog = pystac_client.Client.open(
                self.STAC_URL,
                modifier=planetary_computer.sign_inplace,
            )
            search = catalog.search(
                collections=["landsat-c2-l2"],
                bbox=list(req.bbox_wgs84),
                datetime=f"{req.start_date.isoformat()}/{req.end_date.isoformat()}",
                query={"eo:cloud_cover": {"lt": 35}, "platform": {"in": ["landsat-8", "landsat-9"]}},
                max_items=6,
            )
            items = list(search.items())
        except Exception as exc:
            raise UpstreamUnavailableError(f"Landsat STAC query failed: {exc}") from exc

        if not items:
            raise UpstreamUnavailableError(
                "No cloud-filtered Landsat 8/9 C2 L2 scenes found for the selected AOI and dates."
            )

        results: list[tuple[date, Path, DataProvenance]] = []
        for item in items:
            obs_dt = item.datetime.date() if item.datetime else req.start_date
            st_href = item.assets["lwir11"].href
            qa_href = item.assets["qa_pixel"].href
            st_raw = raw_dir / f"{item.id}_ST_B10.tif"
            qa_raw = raw_dir / f"{item.id}_QA_PIXEL.tif"
            self._download_clipped_asset(st_href, req.bbox_wgs84, st_raw)
            self._download_clipped_asset(qa_href, req.bbox_wgs84, qa_raw)
            proc_path, prov = self._process_scene_files(
                st_raw=st_raw,
                qa_raw=qa_raw,
                proc_dir=proc_dir,
                obs_date=obs_dt,
                data_origin="live_api",
                original_url=st_href.split("?")[0],
            )
            results.append((obs_dt, proc_path, prov))
        return results

    def _download_clipped_asset(
        self, href: str, bbox_wgs84: tuple[float, float, float, float], out_path: Path
    ) -> None:
        with rasterio.open(href) as src:
            dst_bounds = transform_bounds("EPSG:4326", src.crs, *bbox_wgs84)
            window = from_bounds(*dst_bounds, transform=src.transform)
            data = src.read(1, window=window)
            profile = src.profile.copy()
            profile.update(
                driver="GTiff",
                height=data.shape[0],
                width=data.shape[1],
                transform=src.window_transform(window),
                compress="deflate",
            )
            with rasterio.open(out_path, "w", **profile) as dst:
                dst.write(data, 1)

    def _process_scene_files(
        self,
        st_raw: Path,
        qa_raw: Path,
        proc_dir: Path,
        obs_date: date,
        data_origin: str,
        original_url: str,
    ) -> tuple[Path, DataProvenance]:
        raw_diag = validate_geotiff(st_raw)
        validate_geotiff(qa_raw)

        with rasterio.open(st_raw) as st_src, rasterio.open(qa_raw) as qa_src:
            st_dn = st_src.read(1)
            qa_dn = qa_src.read(1)
            lst_c = scale_landsat_lst_celsius(st_dn, qa_dn, nodata_dn=int(st_src.nodata or 0))
            profile = st_src.profile.copy()
            profile.update(dtype="float32", nodata=np.nan, compress="deflate")

        proc_path = proc_dir / f"landsat_{obs_date.isoformat()}_LST_celsius.tif"
        with rasterio.open(proc_path, "w", **profile) as dst:
            dst.write(lst_c, 1)

        proc_diag = validate_geotiff(proc_path)
        valid_pixels = int(np.isfinite(lst_c).sum())
        total_pixels = int(lst_c.size)
        qa_masked_pct = round((1.0 - valid_pixels / max(total_pixels, 1)) * 100.0, 2)

        prov = DataProvenance(
            dataset_name=f"Landsat C2 L2 LST ({obs_date.isoformat()})",
            provider=self.PROVIDER,
            source_key="landsat_c2_l2",
            original_url=original_url,
            spatial_resolution="30m resampled thermal (100m native TIRS)",
            temporal_start=obs_date,
            temporal_end=obs_date,
            crs=proc_diag["crs"],
            units="degrees_celsius",
            license_terms=self.LICENSE,
            data_origin=data_origin,  # type: ignore[arg-type]
            file_format="GeoTIFF",
            raw_file_path=str(st_raw),
            processed_file_path=str(proc_path),
            checksum_sha256=compute_sha256(proc_path),
            completeness_pct=proc_diag["completeness_pct"],
            missing_pixel_pct=qa_masked_pct,
            diagnostics={
                "raw_validation": raw_diag,
                "processed_validation": proc_diag,
                "qa_masked_pct": qa_masked_pct,
                "lst_min_c": round(float(np.nanmin(lst_c)), 2) if valid_pixels else None,
                "lst_max_c": round(float(np.nanmax(lst_c)), 2) if valid_pixels else None,
                "lst_mean_c": round(float(np.nanmean(lst_c)), 2) if valid_pixels else None,
            },
        )
        prov.add_step(
            "qa_pixel_masking",
            "Applied QA_PIXEL bitmask excluding fill, dilated cloud, cirrus, cloud, shadow, snow.",
        )
        prov.add_step(
            "physical_scaling",
            f"Scaled ST_B10 DN via DN * {LST_SCALE_FACTOR} + {LST_ADD_OFFSET_K} - {KELVIN_TO_CELSIUS} -> °C.",
        )
        return proc_path, prov
