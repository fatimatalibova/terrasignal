"""Deterministic physically grounded pilot raw file generator for sample_pilot mode.

Generates authentic raw-format inputs (Landsat uint16 ST_B10 + QA_PIXEL GeoTIFFs,
Sentinel-2 uint16 B04/B08/SCL GeoTIFFs, ERA5-Land Kelvin/meters NetCDF4,
WorldPop float32 100m GeoTIFF, and OSM GeoJSON) for a bounded pilot AOI so that
the complete scaling, masking, reprojection, and analytics pipeline executes identically
to live_api mode without fabricating processed indicator tables.
"""

from datetime import date
import json
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_bounds
from shapely.geometry import LineString, Polygon, mapping
import xarray as xr

from app.core.config import Settings
from app.ingestion.landsat import KELVIN_TO_CELSIUS, LST_ADD_OFFSET_K, LST_SCALE_FACTOR


PILOT_DATES = [
    date(2024, 4, 15),   # Spring
    date(2024, 7, 18),   # Summer peak
    date(2024, 10, 14),  # Autumn
    date(2025, 1, 20),   # Winter
    date(2025, 5, 16),   # Late spring
    date(2025, 7, 22),   # Summer peak 2025
]

# Seasonal baseline meteorological parameters (Madrid-like semi-arid Mediterranean urban climate)
SEASONAL_METEO = {
    date(2024, 4, 15): {"t2m_c": 19.8, "d2m_c": 8.4, "wind": 3.2, "tp_m": 0.0018, "ssrd": 1.95e7, "lst_bias": 6.5},
    date(2024, 7, 18): {"t2m_c": 33.4, "d2m_c": 11.2, "wind": 2.1, "tp_m": 0.0001, "ssrd": 2.68e7, "lst_bias": 13.8},
    date(2024, 10, 14): {"t2m_c": 20.6, "d2m_c": 10.9, "wind": 2.9, "tp_m": 0.0024, "ssrd": 1.48e7, "lst_bias": 5.2},
    date(2025, 1, 20): {"t2m_c": 8.9, "d2m_c": 3.5, "wind": 3.8, "tp_m": 0.0031, "ssrd": 0.89e7, "lst_bias": 2.1},
    date(2025, 5, 16): {"t2m_c": 24.5, "d2m_c": 10.1, "wind": 2.6, "tp_m": 0.0012, "ssrd": 2.24e7, "lst_bias": 9.4},
    date(2025, 7, 22): {"t2m_c": 34.7, "d2m_c": 11.8, "wind": 1.9, "tp_m": 0.0000, "ssrd": 2.75e7, "lst_bias": 14.5},
}


def ensure_pilot_raw_files(
    settings: Settings,
    aoi_id: str,
    bbox_wgs84: tuple[float, float, float, float],
    scene_dates: list[date] | None = None,
    iso3_country: str = "ESP",
    pop_year: int = 2020,
    start_date: date | None = None,
    end_date: date | None = None,
) -> list[date]:
    """Create raw multi-source geospatial files on disk if absent."""
    dates = scene_dates or PILOT_DATES
    min_lon, min_lat, max_lon, max_lat = bbox_wgs84
    rng = np.random.default_rng(seed=42)

    # Spatial grid for raster generation (120 x 120 pixels ~50m resolution over 6km x 6km)
    height, width = 120, 120
    xs = np.linspace(0.0, 1.0, width)
    ys = np.linspace(0.0, 1.0, height)
    gx, gy = np.meshgrid(xs, ys)

    # Underlying urban physical structure:
    # - Dense urban core around (0.38, 0.42)
    # - Industrial / logistics heat island around (0.76, 0.72)
    # - Urban river / park green corridor curving diagonally
    core_dist = np.sqrt((gx - 0.38) ** 2 + (gy - 0.42) ** 2)
    ind_dist = np.sqrt((gx - 0.76) ** 2 + (gy - 0.72) ** 2)
    park_corridor = np.exp(-((gy - (0.78 - 0.55 * gx)) ** 2) / 0.0065)
    urban_core = np.exp(-(core_dist**2) / 0.065)
    industrial_hub = np.exp(-(ind_dist**2) / 0.04)

    urban_density = np.clip(0.85 * urban_core + 0.75 * industrial_hub - 0.65 * park_corridor, 0.05, 0.98)
    vegetation_base = np.clip(0.62 * park_corridor + 0.16 * (1.0 - urban_density) + 0.06, 0.04, 0.88)

    raster_transform = from_bounds(min_lon, min_lat, max_lon, max_lat, width, height)

    # 1. Landsat C2 L2 raw uint16 ST_B10 & QA_PIXEL
    ls_dir = settings.raw_dir / "landsat_c2_l2" / aoi_id
    ls_dir.mkdir(parents=True, exist_ok=True)
    # 2. Sentinel-2 L2A raw uint16 B04, B08, SCL
    s2_dir = settings.raw_dir / "sentinel2_l2a" / aoi_id
    s2_dir.mkdir(parents=True, exist_ok=True)

    for idx, obs_date in enumerate(dates):
        meta = SEASONAL_METEO.get(
            obs_date,
            {"t2m_c": 26.0, "d2m_c": 10.0, "wind": 2.5, "tp_m": 0.001, "ssrd": 2.1e7, "lst_bias": 9.0},
        )
        seasonal_veg_factor = 1.15 if obs_date.month in (4, 5) else (0.86 if obs_date.month in (7, 8) else 0.98)
        ndvi_true = np.clip(
            vegetation_base * seasonal_veg_factor + rng.normal(0.0, 0.025, (height, width)),
            -0.05,
            0.86,
        )

        # Physically realistic LST = T2m + urban surface heating - vegetation evaporative cooling
        lst_c_true = (
            meta["t2m_c"]
            + meta["lst_bias"] * (0.45 + 0.85 * urban_density)
            - 7.8 * ndvi_true
            + rng.normal(0.0, 0.65, (height, width))
        )
        lst_k_true = lst_c_true + KELVIN_TO_CELSIUS
        st_dn = np.clip(
            np.round((lst_k_true - LST_ADD_OFFSET_K) / LST_SCALE_FACTOR),
            1,
            65535,
        ).astype(np.uint16)

        qa_pixel = np.full((height, width), 21824, dtype=np.uint16)  # Typical Landsat clear-land QA bits
        # Inject a realistic small cloud patch on one scene (Oct 2024) to test QA bitmask diagnostics
        if idx == 2:
            qa_pixel[10:24, 85:102] |= (1 << 3) | (1 << 4)  # Cloud + shadow bits

        st_path = ls_dir / f"landsat_{obs_date.isoformat()}_ST_B10.tif"
        qa_path = ls_dir / f"landsat_{obs_date.isoformat()}_QA_PIXEL.tif"
        if not st_path.exists():
            with rasterio.open(
                st_path,
                "w",
                driver="GTiff",
                height=height,
                width=width,
                count=1,
                dtype="uint16",
                crs="EPSG:4326",
                transform=raster_transform,
                nodata=0,
            ) as dst:
                dst.write(st_dn, 1)
        if not qa_path.exists():
            with rasterio.open(
                qa_path,
                "w",
                driver="GTiff",
                height=height,
                width=width,
                count=1,
                dtype="uint16",
                crs="EPSG:4326",
                transform=raster_transform,
            ) as dst:
                dst.write(qa_pixel, 1)

        # Sentinel-2 B04 (Red) & B08 (NIR) scaled by 10000
        red_sr = np.clip(0.24 - 0.14 * ndvi_true + rng.normal(0.0, 0.008, (height, width)), 0.02, 0.45)
        nir_sr = np.clip(red_sr * (1.0 + ndvi_true) / np.maximum(1.0 - ndvi_true, 0.12), 0.03, 0.72)
        b04_dn = np.round(red_sr * 10000.0).astype(np.uint16)
        b08_dn = np.round(nir_sr * 10000.0).astype(np.uint16)
        scl = np.where(ndvi_true >= 0.28, 4, 5).astype(np.uint8)  # 4=vegetation, 5=non-vegetated
        if idx == 2:
            scl[10:24, 85:102] = 9  # High-prob cloud class

        for band_name, arr, dtype in (
            ("B04", b04_dn, "uint16"),
            ("B08", b08_dn, "uint16"),
            ("SCL", scl, "uint8"),
        ):
            out_s2 = s2_dir / f"s2_{obs_date.isoformat()}_{band_name}.tif"
            if not out_s2.exists():
                with rasterio.open(
                    out_s2,
                    "w",
                    driver="GTiff",
                    height=height,
                    width=width,
                    count=1,
                    dtype=dtype,
                    crs="EPSG:4326",
                    transform=raster_transform,
                ) as dst:
                    dst.write(arr, 1)

    # 3. ERA5-Land NetCDF4 raw file
    era_dir = settings.raw_dir / "era5_land" / aoi_id
    era_dir.mkdir(parents=True, exist_ok=True)
    era_start = start_date or dates[0]
    era_end = end_date or dates[-1]
    era_nc = era_dir / f"era5_land_{era_start}_{era_end}.nc"
    if not era_nc.exists():
        lats = np.linspace(max_lat, min_lat, 4)
        lons = np.linspace(min_lon, max_lon, 4)
        times = np.array([np.datetime64(d.isoformat()) for d in dates])
        shape = (len(dates), len(lats), len(lons))
        t2m = np.zeros(shape, dtype=np.float32)
        d2m = np.zeros(shape, dtype=np.float32)
        u10 = np.zeros(shape, dtype=np.float32)
        v10 = np.zeros(shape, dtype=np.float32)
        tp = np.zeros(shape, dtype=np.float32)
        ssrd = np.zeros(shape, dtype=np.float32)
        for i, obs_date in enumerate(dates):
            m = SEASONAL_METEO.get(
                obs_date,
                {"t2m_c": 26.0, "d2m_c": 10.0, "wind": 2.5, "tp_m": 0.001, "ssrd": 2.1e7, "lst_bias": 9.0},
            )
            t2m[i] = m["t2m_c"] + 273.15 + rng.normal(0.0, 0.25, (len(lats), len(lons)))
            d2m[i] = m["d2m_c"] + 273.15 + rng.normal(0.0, 0.20, (len(lats), len(lons)))
            u10[i] = m["wind"] * 0.72 + rng.normal(0.0, 0.15, (len(lats), len(lons)))
            v10[i] = m["wind"] * 0.69 + rng.normal(0.0, 0.15, (len(lats), len(lons)))
            tp[i] = np.full((len(lats), len(lons)), m["tp_m"], dtype=np.float32)
            ssrd[i] = np.full((len(lats), len(lons)), m["ssrd"], dtype=np.float32)
        ds = xr.Dataset(
            {
                "t2m": (("time", "latitude", "longitude"), t2m),
                "d2m": (("time", "latitude", "longitude"), d2m),
                "u10": (("time", "latitude", "longitude"), u10),
                "v10": (("time", "latitude", "longitude"), v10),
                "tp": (("time", "latitude", "longitude"), tp),
                "ssrd": (("time", "latitude", "longitude"), ssrd),
            },
            coords={"time": times, "latitude": lats, "longitude": lons},
        )
        ds.to_netcdf(era_nc)

    # 4. WorldPop 100m population raster (60 x 60 pixels)
    wp_dir = settings.raw_dir / "worldpop" / aoi_id
    wp_dir.mkdir(parents=True, exist_ok=True)
    wp_tif = wp_dir / f"worldpop_{iso3_country}_{pop_year}_100m.tif"
    if not wp_tif.exists():
        wp_h, wp_w = 60, 60
        w_xs = np.linspace(0.0, 1.0, wp_w)
        w_ys = np.linspace(0.0, 1.0, wp_h)
        wx, wy = np.meshgrid(w_xs, w_ys)
        res_core = np.exp(-(((wx - 0.36) ** 2 + (wy - 0.44) ** 2) / 0.08))
        south_res = np.exp(-(((wx - 0.55) ** 2 + (wy - 0.25) ** 2) / 0.05))
        park_mask = np.exp(-((wy - (0.78 - 0.55 * wx)) ** 2) / 0.0065)
        pop_arr = np.clip(
            180.0 * res_core + 145.0 * south_res - 120.0 * park_mask + rng.uniform(5.0, 22.0, (wp_h, wp_w)),
            0.0,
            320.0,
        ).astype(np.float32)
        wp_transform = from_bounds(min_lon, min_lat, max_lon, max_lat, wp_w, wp_h)
        with rasterio.open(
            wp_tif,
            "w",
            driver="GTiff",
            height=wp_h,
            width=wp_w,
            count=1,
            dtype="float32",
            crs="EPSG:4326",
            transform=wp_transform,
            nodata=-99999.0,
        ) as dst:
            dst.write(pop_arr, 1)

    # 5. OpenStreetMap GeoJSON (buildings, roads, parks)
    osm_dir = settings.raw_dir / "osm" / aoi_id
    osm_dir.mkdir(parents=True, exist_ok=True)
    osm_geojson = osm_dir / "osm_urban_features.geojson"
    if not osm_geojson.exists():
        features = []
        osm_id = 100000
        dlon = max_lon - min_lon
        dlat = max_lat - min_lat

        # Generate road grid
        for k in range(1, 10):
            f = k / 10.0
            osm_id += 1
            features.append(
                {
                    "type": "Feature",
                    "properties": {"osm_id": osm_id, "layer": "road", "highway": "secondary"},
                    "geometry": mapping(
                        LineString([(min_lon + f * dlon, min_lat), (min_lon + f * dlon, max_lat)])
                    ),
                }
            )
            osm_id += 1
            features.append(
                {
                    "type": "Feature",
                    "properties": {"osm_id": osm_id, "layer": "road", "highway": "residential"},
                    "geometry": mapping(
                        LineString([(min_lon, min_lat + f * dlat), (max_lon, min_lat + f * dlat)])
                    ),
                }
            )

        # Green parks along the corridor
        for p_idx in range(6):
            fx = 0.12 + p_idx * 0.15
            fy = 0.78 - 0.55 * fx
            cx = min_lon + fx * dlon
            cy = min_lat + fy * dlat
            pw, ph = 0.055 * dlon, 0.055 * dlat
            osm_id += 1
            features.append(
                {
                    "type": "Feature",
                    "properties": {"osm_id": osm_id, "layer": "green_space", "leisure": "park"},
                    "geometry": mapping(
                        Polygon(
                            [
                                (cx - pw, cy - ph),
                                (cx + pw, cy - ph),
                                (cx + pw, cy + ph),
                                (cx - pw, cy + ph),
                                (cx - pw, cy - ph),
                            ]
                        )
                    ),
                }
            )

        # Building footprints concentrated in urban core & industrial hub
        for bx in np.linspace(0.08, 0.92, 16):
            for by in np.linspace(0.08, 0.92, 16):
                dist_park = abs(by - (0.78 - 0.55 * bx))
                if dist_park < 0.08:
                    continue
                dens = 0.85 * np.exp(-((bx - 0.38) ** 2 + (by - 0.42) ** 2) / 0.065) + 0.75 * np.exp(
                    -((bx - 0.76) ** 2 + (by - 0.72) ** 2) / 0.04
                )
                if dens < 0.18 and rng.random() > 0.35:
                    continue
                cx = min_lon + bx * dlon
                cy = min_lat + by * dlat
                bw = (0.012 + 0.014 * min(dens, 1.0)) * dlon
                bh = (0.012 + 0.014 * min(dens, 1.0)) * dlat
                osm_id += 1
                features.append(
                    {
                        "type": "Feature",
                        "properties": {"osm_id": osm_id, "layer": "building", "building": "yes"},
                        "geometry": mapping(
                            Polygon(
                                [
                                    (cx - bw, cy - bh),
                                    (cx + bw, cy - bh),
                                    (cx + bw, cy + bh),
                                    (cx - bw, cy + bh),
                                    (cx - bw, cy - bh),
                                ]
                            )
                        ),
                    }
                )

        osm_geojson.write_text(
            json.dumps({"type": "FeatureCollection", "features": features}),
            encoding="utf-8",
        )

    return dates
