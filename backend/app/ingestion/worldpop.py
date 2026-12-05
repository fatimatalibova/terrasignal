"""WorldPop gridded population distribution ingestion and spatial clipping."""

from datetime import date
from pathlib import Path

import httpx
import numpy as np
import rasterio
from rasterio.windows import from_bounds
from rasterio.warp import transform_bounds

from app.core.config import Settings
from app.ingestion.base import (
    DataProvenance,
    ProviderRequest,
    UpstreamUnavailableError,
    compute_sha256,
    validate_geotiff,
)


class WorldPopIngestor:
    """Ingests WorldPop 100m population counts (persons per pixel) without inventing records."""

    PROVIDER = "WorldPop (University of Southampton)"
    URL = "https://www.worldpop.org/"
    API_URL = "https://www.worldpop.org/rest/data/pop/wpgp"
    LICENSE = "CC BY 4.0 (WorldPop)"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def ingest(
        self,
        req: ProviderRequest,
        iso3_country: str = "ESP",
        pop_year: int = 2020,
    ) -> tuple[Path, DataProvenance]:
        raw_dir = self.settings.raw_dir / "worldpop" / req.aoi_id
        proc_dir = self.settings.processed_dir / "worldpop" / req.aoi_id
        raw_dir.mkdir(parents=True, exist_ok=True)
        proc_dir.mkdir(parents=True, exist_ok=True)

        raw_tif = raw_dir / f"worldpop_{iso3_country}_{pop_year}_100m.tif"
        if req.data_mode == "live_api":
            self._download_worldpop_subset(req, iso3_country, pop_year, raw_tif)
            origin = "live_api"
        else:
            if not raw_tif.exists():
                raise UpstreamUnavailableError(
                    f"Sample pilot WorldPop GeoTIFF missing at {raw_tif}"
                )
            origin = "sample_pilot"

        raw_diag = validate_geotiff(raw_tif)
        proc_tif = proc_dir / f"worldpop_{iso3_country}_{pop_year}_clipped.tif"

        with rasterio.open(raw_tif) as src:
            arr = src.read(1).astype(np.float32)
            nodata = src.nodata if src.nodata is not None else -99999.0
            arr = np.where((arr == nodata) | (arr < 0), 0.0, arr).astype(np.float32)
            prof = src.profile.copy()
            prof.update(dtype="float32", nodata=0.0, compress="deflate")
            with rasterio.open(proc_tif, "w", **prof) as dst:
                dst.write(arr, 1)

        proc_diag = validate_geotiff(proc_tif)
        total_pop = round(float(np.nansum(arr)), 1)

        prov = DataProvenance(
            dataset_name=f"WorldPop 100m Population ({iso3_country} {pop_year})",
            provider=self.PROVIDER,
            source_key="worldpop",
            original_url=self.URL,
            spatial_resolution="100m (~3 arc-seconds)",
            temporal_start=date(pop_year, 1, 1),
            temporal_end=date(pop_year, 12, 31),
            crs=proc_diag["crs"],
            units="persons_per_pixel",
            license_terms=self.LICENSE,
            data_origin=origin,  # type: ignore[arg-type]
            file_format="GeoTIFF",
            raw_file_path=str(raw_tif),
            processed_file_path=str(proc_tif),
            checksum_sha256=compute_sha256(proc_tif),
            completeness_pct=proc_diag["completeness_pct"],
            missing_pixel_pct=raw_diag["missing_pixel_pct"],
            diagnostics={**proc_diag, "total_aoi_population": total_pop},
        )
        prov.add_step(
            "nodata_normalization",
            "Normalized WorldPop negative/nodata cells to 0.0 persons/pixel while preserving counts.",
        )
        return proc_tif, prov

    def _download_worldpop_subset(
        self,
        req: ProviderRequest,
        iso3_country: str,
        pop_year: int,
        out_tif: Path,
    ) -> None:
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.get(self.API_URL, params={"iso3": iso3_country})
                resp.raise_for_status()
                items = resp.json().get("data", [])
            match = next(
                (it for it in items if str(it.get("popyear")) == str(pop_year)),
                items[-1] if items else None,
            )
            if not match or not match.get("files"):
                raise UpstreamUnavailableError(
                    f"No WorldPop raster files returned for {iso3_country} {pop_year}"
                )
            cog_url = match["files"][0]
            with rasterio.open(cog_url) as src:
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
                with rasterio.open(out_tif, "w", **prof) as dst:
                    dst.write(arr, 1)
        except UpstreamUnavailableError:
            raise
        except Exception as exc:
            raise UpstreamUnavailableError(f"WorldPop download failed: {exc}") from exc
