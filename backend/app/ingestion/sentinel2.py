"""Sentinel-2 L2A vegetation ingestion, SCL cloud masking, and NDVI computation."""

from datetime import date
from pathlib import Path

import numpy as np
import pystac_client
import planetary_computer
import rasterio
from rasterio.warp import transform_bounds
from rasterio.windows import from_bounds

from app.core.config import Settings
from app.ingestion.base import (
    CredentialsRequiredError,
    DataProvenance,
    ProviderRequest,
    UpstreamUnavailableError,
    compute_sha256,
    validate_geotiff,
)

# Sentinel-2 Scene Classification Layer (SCL) invalid/cloud classes:
# 0: No Data, 1: Saturated/Defective, 3: Cloud Shadows, 8: Cloud Medium Prob,
# 9: Cloud High Prob, 10: Thin Cirrus
SCL_INVALID_CLASSES = (0, 1, 3, 8, 9, 10)
S2_REFLECTANCE_SCALE = 10000.0


def compute_sentinel2_ndvi(
    b04_red_dn: np.ndarray,
    b08_nir_dn: np.ndarray,
    scl: np.ndarray | None = None,
    radiometric_offset: float = 0.0,
) -> np.ndarray:
    """Compute cloud-masked NDVI = (NIR - Red) / (NIR + Red) from Sentinel-2 L2A bands."""
    valid = (b04_red_dn > 0) & (b08_nir_dn > 0)
    if scl is not None:
        valid &= ~np.isin(scl, SCL_INVALID_CLASSES)

    red = (b04_red_dn.astype(np.float32) + radiometric_offset) / S2_REFLECTANCE_SCALE
    nir = (b08_nir_dn.astype(np.float32) + radiometric_offset) / S2_REFLECTANCE_SCALE

    denom = nir + red
    valid &= np.abs(denom) > 1e-6
    ndvi = np.where(valid, (nir - red) / np.where(valid, denom, 1.0), np.nan)
    ndvi = np.where((ndvi >= -1.0) & (ndvi <= 1.0), ndvi, np.nan)
    return ndvi.astype(np.float32)


class Sentinel2Ingestor:
    """Ingests Sentinel-2 L2A Red (B04), NIR (B08), and SCL to produce calibrated NDVI."""

    PROVIDER = "Copernicus Sentinel-2 L2A / Planetary Computer STAC"
    URL = "https://dataspace.copernicus.eu/"
    STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"
    LICENSE = "Copernicus Sentinel Data Terms (Free & Open)"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def ingest(
        self,
        req: ProviderRequest,
        scene_dates: list[date],
    ) -> list[tuple[date, Path, DataProvenance]]:
        raw_dir = self.settings.raw_dir / "sentinel2_l2a" / req.aoi_id
        proc_dir = self.settings.processed_dir / "sentinel2_l2a" / req.aoi_id
        raw_dir.mkdir(parents=True, exist_ok=True)
        proc_dir.mkdir(parents=True, exist_ok=True)

        if req.data_mode == "live_api":
            return self._ingest_live_stac(req, raw_dir, proc_dir)

        results: list[tuple[date, Path, DataProvenance]] = []
        for obs_date in scene_dates:
            b04_path = raw_dir / f"s2_{obs_date.isoformat()}_B04.tif"
            b08_path = raw_dir / f"s2_{obs_date.isoformat()}_B08.tif"
            scl_path = raw_dir / f"s2_{obs_date.isoformat()}_SCL.tif"
            if not (b04_path.exists() and b08_path.exists() and scl_path.exists()):
                raise UpstreamUnavailableError(
                    f"Sample pilot raw Sentinel-2 bands missing for {obs_date}"
                )
            proc_path, prov = self._process_ndvi_files(
                b04_path, b08_path, scl_path, proc_dir, obs_date, "sample_pilot", self.URL
            )
            results.append((obs_date, proc_path, prov))
        return results

    def _ingest_live_stac(
        self,
        req: ProviderRequest,
        raw_dir: Path,
        proc_dir: Path,
    ) -> list[tuple[date, Path, DataProvenance]]:
        if not (
            (self.settings.cdse_client_id and self.settings.cdse_client_secret)
            or self.settings.planetary_computer_api_key
        ):
            raise CredentialsRequiredError(
                provider="Copernicus Data Space Ecosystem / Sentinel-2",
                missing_vars=["CDSE_CLIENT_ID & CDSE_CLIENT_SECRET (or PLANETARY_COMPUTER_API_KEY)"],
                instructions=(
                    "Register free at https://dataspace.copernicus.eu/ or set "
                    "TERRASIGNAL_DATA_MODE=sample_pilot."
                ),
            )
        try:
            catalog = pystac_client.Client.open(
                self.STAC_URL,
                modifier=planetary_computer.sign_inplace,
            )
            search = catalog.search(
                collections=["sentinel-2-l2a"],
                bbox=list(req.bbox_wgs84),
                datetime=f"{req.start_date.isoformat()}/{req.end_date.isoformat()}",
                query={"eo:cloud_cover": {"lt": 25}},
                max_items=6,
            )
            items = list(search.items())
        except Exception as exc:
            raise UpstreamUnavailableError(f"Sentinel-2 STAC query failed: {exc}") from exc

        if not items:
            raise UpstreamUnavailableError("No low-cloud Sentinel-2 L2A scenes matched query.")

        results: list[tuple[date, Path, DataProvenance]] = []
        for item in items:
            obs_dt = item.datetime.date() if item.datetime else req.start_date
            b04_path = raw_dir / f"{item.id}_B04.tif"
            b08_path = raw_dir / f"{item.id}_B08.tif"
            scl_path = raw_dir / f"{item.id}_SCL.tif"
            for asset_key, out in (("B04", b04_path), ("B08", b08_path), ("SCL", scl_path)):
                href = item.assets[asset_key].href
                with rasterio.open(href) as src:
                    bounds = transform_bounds("EPSG:4326", src.crs, *req.bbox_wgs84)
                    win = from_bounds(*bounds, transform=src.transform)
                    arr = src.read(1, window=win)
                    prof = src.profile.copy()
                    prof.update(
                        driver="GTiff",
                        height=arr.shape[0],
                        width=arr.shape[1],
                        transform=src.window_transform(win),
                        compress="deflate",
                    )
                    with rasterio.open(out, "w", **prof) as dst:
                        dst.write(arr, 1)
            proc_path, prov = self._process_ndvi_files(
                b04_path,
                b08_path,
                scl_path,
                proc_dir,
                obs_dt,
                "live_api",
                item.assets["B04"].href.split("?")[0],
            )
            results.append((obs_dt, proc_path, prov))
        return results

    def _process_ndvi_files(
        self,
        b04_path: Path,
        b08_path: Path,
        scl_path: Path,
        proc_dir: Path,
        obs_date: date,
        data_origin: str,
        original_url: str,
    ) -> tuple[Path, DataProvenance]:
        validate_geotiff(b04_path)
        validate_geotiff(b08_path)
        validate_geotiff(scl_path)

        with rasterio.open(b04_path) as r4, rasterio.open(b08_path) as r8, rasterio.open(scl_path) as rscl:
            red = r4.read(1)
            nir = r8.read(1)
            scl = rscl.read(1)
            ndvi = compute_sentinel2_ndvi(red, nir, scl)
            prof = r4.profile.copy()
            prof.update(dtype="float32", nodata=np.nan, compress="deflate")

        proc_path = proc_dir / f"s2_{obs_date.isoformat()}_NDVI.tif"
        with rasterio.open(proc_path, "w", **prof) as dst:
            dst.write(ndvi, 1)

        diag = validate_geotiff(proc_path)
        valid_count = int(np.isfinite(ndvi).sum())
        prov = DataProvenance(
            dataset_name=f"Sentinel-2 L2A NDVI ({obs_date.isoformat()})",
            provider=self.PROVIDER,
            source_key="sentinel2_l2a",
            original_url=original_url,
            spatial_resolution="10m (B04/B08), 20m SCL",
            temporal_start=obs_date,
            temporal_end=obs_date,
            crs=diag["crs"],
            units="dimensionless_ndvi_-1_to_1",
            license_terms=self.LICENSE,
            data_origin=data_origin,  # type: ignore[arg-type]
            file_format="GeoTIFF",
            raw_file_path=str(b04_path),
            processed_file_path=str(proc_path),
            checksum_sha256=compute_sha256(proc_path),
            completeness_pct=diag["completeness_pct"],
            missing_pixel_pct=diag["missing_pixel_pct"],
            diagnostics={
                **diag,
                "ndvi_mean": round(float(np.nanmean(ndvi)), 4) if valid_count else None,
                "vegetated_fraction_ge_0_3": (
                    round(float((ndvi[np.isfinite(ndvi)] >= 0.30).mean()), 4)
                    if valid_count
                    else None
                ),
            },
        )
        prov.add_step(
            "scl_cloud_masking",
            f"Masked Sentinel-2 SCL classes {SCL_INVALID_CLASSES}.",
        )
        prov.add_step(
            "ndvi_calculation",
            "Computed NDVI = (B08 - B04) / (B08 + B04) after 10000x reflectance scaling.",
        )
        return proc_path, prov
