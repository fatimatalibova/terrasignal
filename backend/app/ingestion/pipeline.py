"""Multi-provider ingestion pipeline coordinator."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from app.core.config import Settings
from app.ingestion.base import DataProvenance, ProviderRequest
from app.ingestion.copernicus_era5 import CopernicusERA5Ingestor
from app.ingestion.landsat import LandsatC2L2Ingestor
from app.ingestion.osm import OpenStreetMapIngestor
from app.ingestion.pilot_generator import PILOT_DATES, ensure_pilot_raw_files
from app.ingestion.sentinel2 import Sentinel2Ingestor
from app.ingestion.worldpop import WorldPopIngestor


@dataclass
class IngestedBundle:
    landsat_scenes: list[tuple[date, Path, DataProvenance]]
    sentinel2_scenes: list[tuple[date, Path, DataProvenance]]
    era5_nc_path: Path
    era5_provenance: DataProvenance
    worldpop_tif_path: Path
    worldpop_provenance: DataProvenance
    osm_geojson_path: Path
    osm_provenance: DataProvenance

    @property
    def all_provenances(self) -> list[DataProvenance]:
        provs: list[DataProvenance] = []
        provs.extend(p for _, _, p in self.landsat_scenes)
        provs.extend(p for _, _, p in self.sentinel2_scenes)
        provs.extend([self.era5_provenance, self.worldpop_provenance, self.osm_provenance])
        return provs


class IngestionPipeline:
    """Coordinates independent ingestion modules and returns validated processed files + provenance."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.landsat = LandsatC2L2Ingestor(settings)
        self.sentinel2 = Sentinel2Ingestor(settings)
        self.era5 = CopernicusERA5Ingestor(settings)
        self.worldpop = WorldPopIngestor(settings)
        self.osm = OpenStreetMapIngestor(settings)

    def run(
        self,
        req: ProviderRequest,
        iso3_country: str = "ESP",
        pop_year: int = 2020,
    ) -> IngestedBundle:
        scene_dates = [
            d for d in PILOT_DATES if req.start_date <= d <= req.end_date
        ] or PILOT_DATES
        if req.data_mode == "sample_pilot":
            ensure_pilot_raw_files(
                self.settings,
                aoi_id=req.aoi_id,
                bbox_wgs84=req.bbox_wgs84,
                scene_dates=scene_dates,
                iso3_country=iso3_country,
                pop_year=pop_year,
                start_date=req.start_date,
                end_date=req.end_date,
            )

        landsat_scenes = self.landsat.ingest(req, scene_dates=scene_dates)
        sentinel2_scenes = self.sentinel2.ingest(req, scene_dates=scene_dates)
        era5_nc, era5_prov = self.era5.ingest(req)
        wp_tif, wp_prov = self.worldpop.ingest(req, iso3_country=iso3_country, pop_year=pop_year)
        osm_geojson, osm_prov = self.osm.ingest(req)

        return IngestedBundle(
            landsat_scenes=landsat_scenes,
            sentinel2_scenes=sentinel2_scenes,
            era5_nc_path=era5_nc,
            era5_provenance=era5_prov,
            worldpop_tif_path=wp_tif,
            worldpop_provenance=wp_prov,
            osm_geojson_path=osm_geojson,
            osm_provenance=osm_prov,
        )
