"""Geospatial grid generation, CRS reprojection, and multi-source zonal aggregation."""

from dataclasses import dataclass
from datetime import date
import math
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import geometry_mask
from rasterio.warp import Resampling, reproject
import xarray as xr
from pyproj import Transformer
from shapely.geometry import Polygon, box, mapping, shape

from app.ingestion.pipeline import IngestedBundle


def select_utm_epsg(lon: float, lat: float) -> int:
    """Select standard WGS84 UTM EPSG code from AOI centroid coordinates."""
    zone = int(math.floor((lon + 180.0) / 6.0) + 1)
    zone = max(1, min(60, zone))
    return (32600 + zone) if lat >= 0 else (32700 + zone)


def determine_season(obs_date: date, centroid_lat: float) -> str:
    """Assign meteorological season adjusted for hemisphere."""
    m = obs_date.month
    if centroid_lat >= 0:
        if m in (3, 4, 5):
            return "spring"
        if m in (6, 7, 8):
            return "summer"
        if m in (9, 10, 11):
            return "autumn"
        return "winter"
    if m in (3, 4, 5):
        return "autumn"
    if m in (6, 7, 8):
        return "winter"
    if m in (9, 10, 11):
        return "spring"
    return "summer"


@dataclass
class GridCell:
    cell_code: str
    neighborhood_name: str
    geometry_wgs84: dict[str, Any]
    geometry_utm: Polygon
    centroid_lon: float
    centroid_lat: float
    area_km2: float


def _sector_label(rel_x: float, rel_y: float) -> str:
    horiz = "West" if rel_x < 0.33 else ("East" if rel_x > 0.67 else "Central")
    vert = "South" if rel_y < 0.33 else ("North" if rel_y > 0.67 else "Mid")
    if horiz == "Central" and vert == "Mid":
        return "Central Core"
    return f"{vert}-{horiz} District"


def build_analysis_grid(
    aoi_geojson: dict[str, Any],
    resolution_m: int = 250,
    max_cells: int = 900,
) -> tuple[int, float, list[GridCell]]:
    """Build a metric UTM analysis grid clipped to the AOI and returned with WGS84 geometries."""
    geom_wgs84 = shape(aoi_geojson)
    if not geom_wgs84.is_valid:
        geom_wgs84 = geom_wgs84.buffer(0)
    centroid = geom_wgs84.centroid
    utm_epsg = select_utm_epsg(centroid.x, centroid.y)

    to_utm = Transformer.from_crs("EPSG:4326", f"EPSG:{utm_epsg}", always_xy=True)
    to_wgs = Transformer.from_crs(f"EPSG:{utm_epsg}", "EPSG:4326", always_xy=True)

    gdf_wgs = gpd.GeoDataFrame(geometry=[geom_wgs84], crs="EPSG:4326")
    geom_utm = gdf_wgs.to_crs(epsg=utm_epsg).geometry.iloc[0]
    area_km2 = round(float(geom_utm.area / 1_000_000.0), 4)

    minx, miny, maxx, maxy = geom_utm.bounds
    step = float(resolution_m)
    nx = max(1, int(math.ceil((maxx - minx) / step)))
    ny = max(1, int(math.ceil((maxy - miny) / step)))
    while nx * ny > max_cells:
        step *= 1.25
        nx = max(1, int(math.ceil((maxx - minx) / step)))
        ny = max(1, int(math.ceil((maxy - miny) / step)))

    cells: list[GridCell] = []
    span_x = max(maxx - minx, 1.0)
    span_y = max(maxy - miny, 1.0)

    for ix in range(nx):
        for iy in range(ny):
            x0 = minx + ix * step
            y0 = miny + iy * step
            x1 = min(x0 + step, maxx)
            y1 = min(y0 + step, maxy)
            cell_utm = box(x0, y0, x1, y1).intersection(geom_utm)
            if cell_utm.is_empty or cell_utm.area < (step * step * 0.10):
                continue
            if cell_utm.geom_type == "MultiPolygon":
                cell_utm = max(cell_utm.geoms, key=lambda g: g.area)
            if cell_utm.geom_type != "Polygon":
                continue

            c_utm = cell_utm.centroid
            c_lon, c_lat = to_wgs.transform(c_utm.x, c_utm.y)
            rel_x = (c_utm.x - minx) / span_x
            rel_y = (c_utm.y - miny) / span_y

            wgs_poly = gpd.GeoSeries([cell_utm], crs=f"EPSG:{utm_epsg}").to_crs("EPSG:4326").iloc[0]
            cells.append(
                GridCell(
                    cell_code=f"R{iy:02d}_C{ix:02d}",
                    neighborhood_name=_sector_label(rel_x, rel_y),
                    geometry_wgs84=mapping(wgs_poly),
                    geometry_utm=cell_utm,
                    centroid_lon=round(float(c_lon), 6),
                    centroid_lat=round(float(c_lat), 6),
                    area_km2=round(float(cell_utm.area / 1_000_000.0), 6),
                )
            )
    return utm_epsg, area_km2, cells


def _sample_raster_per_cell(
    raster_path: Path,
    cells: list[GridCell],
    utm_epsg: int,
    stat: str = "mean",
) -> tuple[np.ndarray, np.ndarray]:
    """Reproject raster to local UTM if needed and compute zonal mean/sum + valid pixel ratio."""
    with rasterio.open(raster_path) as src:
        src_arr = src.read(1).astype(np.float32)
        if src.nodata is not None and not np.isnan(src.nodata):
            src_arr = np.where(src_arr == src.nodata, np.nan, src_arr)

        if src.crs and src.crs.to_epsg() != utm_epsg:
            bounds_utm = gpd.GeoSeries([c.geometry_utm for c in cells], crs=f"EPSG:{utm_epsg}").total_bounds
            res = max(30.0, min(100.0, (bounds_utm[2] - bounds_utm[0]) / 120.0))
            width = max(16, int(math.ceil((bounds_utm[2] - bounds_utm[0]) / res)))
            height = max(16, int(math.ceil((bounds_utm[3] - bounds_utm[1]) / res)))
            dst_transform = rasterio.transform.from_bounds(*bounds_utm, width, height)
            dst_arr = np.full((height, width), np.nan, dtype=np.float32)
            reproject(
                source=src_arr,
                destination=dst_arr,
                src_transform=src.transform,
                src_crs=src.crs,
                dst_transform=dst_transform,
                dst_crs=f"EPSG:{utm_epsg}",
                resampling=Resampling.bilinear if stat == "mean" else Resampling.nearest,
                src_nodata=np.nan,
                dst_nodata=np.nan,
            )
            arr = dst_arr
            transform = dst_transform
        else:
            arr = src_arr
            transform = src.transform

    values = np.full(len(cells), np.nan, dtype=np.float32)
    valid_ratios = np.zeros(len(cells), dtype=np.float32)
    for idx, cell in enumerate(cells):
        mask = geometry_mask(
            [cell.geometry_utm],
            out_shape=arr.shape,
            transform=transform,
            invert=True,
            all_touched=True,
        )
        subset = arr[mask]
        if subset.size == 0:
            continue
        finite = subset[np.isfinite(subset)]
        valid_ratios[idx] = float(finite.size) / float(subset.size)
        if finite.size == 0:
            continue
        values[idx] = float(np.sum(finite) if stat == "sum" else np.mean(finite))
    return values, valid_ratios


def _compute_osm_metrics(
    osm_geojson_path: Path,
    cells: list[GridCell],
    utm_epsg: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compute per-cell building_footprint_ratio, road_density_km_km2, green_space_ratio."""
    n = len(cells)
    building_ratio = np.zeros(n, dtype=np.float32)
    road_density = np.zeros(n, dtype=np.float32)
    green_ratio = np.zeros(n, dtype=np.float32)

    gdf = gpd.read_file(osm_geojson_path)
    if len(gdf) == 0:
        return building_ratio, road_density, green_ratio

    gdf_utm = gdf.to_crs(epsg=utm_epsg)
    layer_col = "layer" if "layer" in gdf_utm.columns else None

    buildings = (
        gdf_utm[gdf_utm[layer_col] == "building"]
        if layer_col
        else gdf_utm[gdf_utm.geometry.geom_type.isin(["Polygon", "MultiPolygon"])]
    )
    roads = (
        gdf_utm[gdf_utm[layer_col] == "road"]
        if layer_col
        else gdf_utm[gdf_utm.geometry.geom_type.isin(["LineString", "MultiLineString"])]
    )
    greens = (
        gdf_utm[gdf_utm[layer_col] == "green_space"]
        if layer_col
        else gpd.GeoDataFrame(geometry=[], crs=gdf_utm.crs)
    )

    b_sindex = buildings.sindex if len(buildings) > 0 else None
    r_sindex = roads.sindex if len(roads) > 0 else None
    g_sindex = greens.sindex if len(greens) > 0 else None

    for idx, cell in enumerate(cells):
        c_geom = cell.geometry_utm
        c_area_m2 = max(c_geom.area, 1.0)
        c_area_km2 = max(cell.area_km2, 1e-6)

        if b_sindex is not None:
            cand = buildings.iloc[list(b_sindex.intersection(c_geom.bounds))]
            if len(cand) > 0:
                b_area = cand.geometry.intersection(c_geom).area.sum()
                building_ratio[idx] = float(np.clip(b_area / c_area_m2, 0.0, 1.0))

        if r_sindex is not None:
            cand = roads.iloc[list(r_sindex.intersection(c_geom.bounds))]
            if len(cand) > 0:
                r_len_km = cand.geometry.intersection(c_geom).length.sum() / 1000.0
                road_density[idx] = float(max(0.0, r_len_km / c_area_km2))

        if g_sindex is not None:
            cand = greens.iloc[list(g_sindex.intersection(c_geom.bounds))]
            if len(cand) > 0:
                g_area = cand.geometry.intersection(c_geom).area.sum()
                green_ratio[idx] = float(np.clip(g_area / c_area_m2, 0.0, 1.0))

    return building_ratio, road_density, green_ratio


def _extract_era5_for_date(
    era5_nc_path: Path,
    obs_date: date,
    cells: list[GridCell],
) -> dict[str, np.ndarray]:
    """Interpolate/sample ERA5-Land meteorological fields for each cell centroid and date."""
    n = len(cells)
    out = {
        "air_temp_2m_celsius": np.full(n, np.nan, dtype=np.float32),
        "dewpoint_2m_celsius": np.full(n, np.nan, dtype=np.float32),
        "relative_humidity_pct": np.full(n, np.nan, dtype=np.float32),
        "wind_speed_10m_ms": np.full(n, np.nan, dtype=np.float32),
        "precipitation_mm": np.full(n, np.nan, dtype=np.float32),
        "solar_radiation_jm2": np.full(n, np.nan, dtype=np.float32),
    }
    with xr.open_dataset(era5_nc_path) as ds:
        time_coord = "time" if "time" in ds.coords else "valid_time"
        lat_coord = "latitude" if "latitude" in ds.coords else "lat"
        lon_coord = "longitude" if "longitude" in ds.coords else "lon"
        ds_t = ds.sel({time_coord: np.datetime64(obs_date.isoformat())}, method="nearest")
        lats = xr.DataArray([c.centroid_lat for c in cells], dims="cell")
        lons = xr.DataArray([c.centroid_lon for c in cells], dims="cell")
        sampled = ds_t.interp({lat_coord: lats, lon_coord: lons}, method="nearest")
        for key in out:
            if key in sampled:
                out[key] = sampled[key].values.astype(np.float32)
    return out


def aggregate_bundle_to_dataframe(
    bundle: IngestedBundle,
    cells: list[GridCell],
    utm_epsg: int,
    data_origin: str,
) -> pd.DataFrame:
    """Align Landsat LST, Sentinel-2 NDVI, ERA5-Land, WorldPop, and OSM onto SpatialUnits."""
    # Static layers: WorldPop + OSM
    pop_counts, _ = _sample_raster_per_cell(bundle.worldpop_tif_path, cells, utm_epsg, stat="sum")
    # Preserve exact WorldPop total across AOI (scale sum if bilinear/nearest resampling shifted counts)
    with rasterio.open(bundle.worldpop_tif_path) as wp_src:
        wp_total = float(np.nansum(wp_src.read(1)))
    grid_pop_sum = float(np.nansum(pop_counts))
    if grid_pop_sum > 0 and wp_total > 0:
        pop_counts = pop_counts * (wp_total / grid_pop_sum)

    b_ratio, road_dens, g_ratio = _compute_osm_metrics(bundle.osm_geojson_path, cells, utm_epsg)

    s2_by_date = {d: path for d, path, _ in bundle.sentinel2_scenes}
    rows: list[dict[str, Any]] = []

    for obs_date, lst_path, _ in bundle.landsat_scenes:
        lst_vals, lst_valid_ratio = _sample_raster_per_cell(lst_path, cells, utm_epsg, stat="mean")
        s2_path = s2_by_date.get(obs_date)
        if s2_path is None and bundle.sentinel2_scenes:
            # Nearest temporal Sentinel-2 match
            s2_path = min(
                bundle.sentinel2_scenes,
                key=lambda item: abs((item[0] - obs_date).days),
            )[1]
        if s2_path is not None:
            ndvi_vals, _ = _sample_raster_per_cell(s2_path, cells, utm_epsg, stat="mean")
            veg_cov_pct = np.full(len(cells), np.nan, dtype=np.float32)
            for idx, _cell in enumerate(cells):
                if np.isfinite(ndvi_vals[idx]):
                    veg_cov_pct[idx] = float(
                        np.clip((ndvi_vals[idx] - 0.12) / 0.55 * 100.0, 0.0, 100.0)
                    )
        else:
            ndvi_vals = np.full(len(cells), np.nan, dtype=np.float32)
            veg_cov_pct = np.full(len(cells), np.nan, dtype=np.float32)

        meteo = _extract_era5_for_date(bundle.era5_nc_path, obs_date, cells)

        for idx, cell in enumerate(cells):
            pop_c = float(pop_counts[idx]) if np.isfinite(pop_counts[idx]) else 0.0
            pop_d = pop_c / max(cell.area_km2, 1e-6)
            ndvi_v = float(ndvi_vals[idx]) if np.isfinite(ndvi_vals[idx]) else None
            b_r = float(b_ratio[idx])
            r_d = float(road_dens[idx])
            g_r = float(g_ratio[idx])

            # Conservative impervious proxy combining mapped built footprints, road density, and low NDVI
            road_area_proxy = min(0.35, r_d * 0.012)
            veg_suppression = (1.0 - max(0.0, min(1.0, ((ndvi_v or 0.2) + 0.1) / 0.8))) * 0.45
            imp_proxy = float(np.clip(b_r + road_area_proxy + veg_suppression * (1.0 - g_r), 0.0, 1.0))

            rows.append(
                {
                    "cell_code": cell.cell_code,
                    "neighborhood_name": cell.neighborhood_name,
                    "centroid_lon": cell.centroid_lon,
                    "centroid_lat": cell.centroid_lat,
                    "area_km2": cell.area_km2,
                    "observation_date": obs_date,
                    "season": determine_season(obs_date, cell.centroid_lat),
                    "data_origin": data_origin,
                    "lst_celsius": round(float(lst_vals[idx]), 3) if np.isfinite(lst_vals[idx]) else None,
                    "lst_valid_pixel_ratio": round(float(lst_valid_ratio[idx]), 4),
                    "air_temp_2m_celsius": (
                        round(float(meteo["air_temp_2m_celsius"][idx]), 3)
                        if np.isfinite(meteo["air_temp_2m_celsius"][idx])
                        else None
                    ),
                    "dewpoint_2m_celsius": (
                        round(float(meteo["dewpoint_2m_celsius"][idx]), 3)
                        if np.isfinite(meteo["dewpoint_2m_celsius"][idx])
                        else None
                    ),
                    "relative_humidity_pct": (
                        round(float(meteo["relative_humidity_pct"][idx]), 2)
                        if np.isfinite(meteo["relative_humidity_pct"][idx])
                        else None
                    ),
                    "wind_speed_10m_ms": (
                        round(float(meteo["wind_speed_10m_ms"][idx]), 3)
                        if np.isfinite(meteo["wind_speed_10m_ms"][idx])
                        else None
                    ),
                    "solar_radiation_jm2": (
                        round(float(meteo["solar_radiation_jm2"][idx]), 1)
                        if np.isfinite(meteo["solar_radiation_jm2"][idx])
                        else None
                    ),
                    "precipitation_mm": (
                        round(float(meteo["precipitation_mm"][idx]), 3)
                        if np.isfinite(meteo["precipitation_mm"][idx])
                        else None
                    ),
                    "ndvi_mean": round(ndvi_v, 4) if ndvi_v is not None else None,
                    "vegetation_coverage_pct": (
                        round(float(veg_cov_pct[idx]), 2)
                        if np.isfinite(veg_cov_pct[idx])
                        else None
                    ),
                    "population_count": round(pop_c, 2),
                    "population_density_km2": round(pop_d, 2),
                    "building_footprint_ratio": round(b_r, 4),
                    "road_density_km_km2": round(r_d, 3),
                    "green_space_ratio": round(g_r, 4),
                    "impervious_proxy_ratio": round(imp_proxy, 4),
                }
            )

    return pd.DataFrame(rows)
