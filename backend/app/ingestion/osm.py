"""OpenStreetMap Overpass urban morphology (buildings, roads, green spaces) ingestion."""

from datetime import date
import json
from pathlib import Path
from typing import Any

import geopandas as gpd
import httpx
from shapely.geometry import LineString, Polygon, mapping

from app.core.config import Settings
from app.ingestion.base import (
    DataProvenance,
    ProviderRequest,
    UpstreamUnavailableError,
    compute_sha256,
    validate_geojson,
)


class OpenStreetMapIngestor:
    """Ingests OSM buildings, road networks, and green/recreation spaces via Overpass API."""

    PROVIDER = "OpenStreetMap Contributors (Overpass API)"
    URL = "https://www.openstreetmap.org/"
    LICENSE = "ODbL 1.0 (Open Database License)"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def ingest(self, req: ProviderRequest) -> tuple[Path, DataProvenance]:
        raw_dir = self.settings.raw_dir / "osm" / req.aoi_id
        proc_dir = self.settings.processed_dir / "osm" / req.aoi_id
        raw_dir.mkdir(parents=True, exist_ok=True)
        proc_dir.mkdir(parents=True, exist_ok=True)

        raw_geojson = raw_dir / "osm_urban_features.geojson"
        if req.data_mode == "live_api":
            self._fetch_overpass_geojson(req, raw_geojson)
            origin = "live_api"
        else:
            if not raw_geojson.exists():
                raise UpstreamUnavailableError(
                    f"Sample pilot OSM GeoJSON missing at {raw_geojson}"
                )
            origin = "sample_pilot"

        raw_diag = validate_geojson(raw_geojson)

        gdf = gpd.read_file(raw_geojson)
        if len(gdf) > 0:
            if "osm_id" in gdf.columns:
                gdf = gdf.drop_duplicates(subset=["osm_id"])
            gdf["geometry"] = gdf.geometry.buffer(0).where(
                gdf.geometry.geom_type.isin(["Polygon", "MultiPolygon"]),
                gdf.geometry,
            )
            gdf = gdf[gdf.geometry.is_valid & ~gdf.geometry.is_empty]

        proc_geojson = proc_dir / "osm_urban_features_cleaned.geojson"
        gdf.to_file(proc_geojson, driver="GeoJSON")
        proc_diag = validate_geojson(proc_geojson)

        prov = DataProvenance(
            dataset_name="OpenStreetMap Urban Morphology (Buildings, Roads, Green Space)",
            provider=self.PROVIDER,
            source_key="openstreetmap",
            original_url=self.URL,
            spatial_resolution="Vector footprints & centerlines",
            temporal_start=req.start_date,
            temporal_end=req.end_date,
            crs="EPSG:4326",
            units="vector_geometry",
            license_terms=self.LICENSE,
            data_origin=origin,  # type: ignore[arg-type]
            file_format="GeoJSON",
            raw_file_path=str(raw_geojson),
            processed_file_path=str(proc_geojson),
            checksum_sha256=compute_sha256(proc_geojson),
            completeness_pct=100.0 if proc_diag["feature_count"] > 0 else 0.0,
            missing_pixel_pct=0.0,
            diagnostics={"raw": raw_diag, "processed": proc_diag},
        )
        prov.add_step(
            "geometry_repair_and_dedup",
            "Deduplicated osm_id records and repaired polygon self-intersections.",
        )
        return proc_geojson, prov

    def _fetch_overpass_geojson(self, req: ProviderRequest, out_path: Path) -> None:
        min_lon, min_lat, max_lon, max_lat = req.bbox_wgs84
        bbox_str = f"{min_lat},{min_lon},{max_lat},{max_lon}"
        query = f"""
        [out:json][timeout:45];
        (
          way["building"]({bbox_str});
          way["highway"~"^(motorway|trunk|primary|secondary|tertiary|residential)$"]({bbox_str});
          way["leisure"~"^(park|garden|recreation_ground)$"]({bbox_str});
          way["landuse"~"^(forest|grass|meadow|park)$"]({bbox_str});
        );
        out body;
        >;
        out skel qt;
        """
        try:
            with httpx.Client(timeout=50.0) as client:
                resp = client.post(self.settings.overpass_api_url, data={"data": query})
                resp.raise_for_status()
                payload = resp.json()
        except Exception as exc:
            raise UpstreamUnavailableError(f"Overpass API request failed: {exc}") from exc

        features = self._overpass_json_to_features(payload)
        collection = {"type": "FeatureCollection", "features": features}
        out_path.write_text(json.dumps(collection), encoding="utf-8")

    @staticmethod
    def _overpass_json_to_features(payload: dict[str, Any]) -> list[dict[str, Any]]:
        nodes = {
            el["id"]: (el["lon"], el["lat"])
            for el in payload.get("elements", [])
            if el.get("type") == "node"
        }
        features: list[dict[str, Any]] = []
        for el in payload.get("elements", []):
            if el.get("type") != "way":
                continue
            coords = [nodes[nid] for nid in el.get("nodes", []) if nid in nodes]
            if len(coords) < 2:
                continue
            tags = el.get("tags", {})
            if "building" in tags and len(coords) >= 4 and coords[0] == coords[-1]:
                geom = Polygon(coords)
                layer = "building"
            elif (
                ("leisure" in tags or "landuse" in tags)
                and len(coords) >= 4
                and coords[0] == coords[-1]
            ):
                geom = Polygon(coords)
                layer = "green_space"
            elif "highway" in tags:
                geom = LineString(coords)
                layer = "road"
            else:
                continue
            features.append(
                {
                    "type": "Feature",
                    "properties": {"osm_id": el["id"], "layer": layer, **tags},
                    "geometry": mapping(geom),
                }
            )
        return features
