# TerraSignal Data Dictionary

All spatial indicators are computed per `SpatialUnit` (default 250m x 250m grid cell in local UTM, stored in WGS84 `EPSG:4326` for API/MapLibre delivery) and tagged with `dataset_id`, `observation_date`, and `data_origin` (`live_api` or `sample_pilot`).

## 1. Physical & Meteorological Observations (Never Conflated)

| Field | Units | Source | Definition & Distinction |
|---|---|---|---|
| `lst_celsius` | °C | USGS Landsat C2 L2 (`ST_B10`) | **Land Surface Temperature** (radiometric skin temperature of rooftops, pavement, soil, canopy). Scaled via `DN * 0.00341802 + 149.0 - 273.15` after `QA_PIXEL` cloud/shadow/fill masking. **Not air temperature.** |
| `lst_valid_pixel_ratio` | 0–1 ratio | Landsat `QA_PIXEL` | Fraction of Landsat pixels inside the cell passing quality bitmask checks. Low values indicate high cloud-mask uncertainty. |
| `air_temp_2m_celsius` | °C | Copernicus ERA5-Land (`t2m`) | **Near-surface air temperature** at 2m height (~9km native resolution interpolated/sampled to cell). |
| `dewpoint_2m_celsius` | °C | Copernicus ERA5-Land (`d2m`) | Near-surface dewpoint temperature at 2m height. |
| `relative_humidity_pct` | % (0–100) | Derived from `t2m`, `d2m` | Computed via Magnus-Tetens saturation vapor pressure formula; never assumed constant. |
| `wind_speed_10m_ms` | m/s | Copernicus ERA5-Land (`u10`, `v10`) | Magnitude $\sqrt{u_{10}^2 + v_{10}^2}$ at 10m height. |
| `solar_radiation_jm2` | $J/m^2$ | Copernicus ERA5-Land (`ssrd`) | Surface solar radiation downwards. |
| `precipitation_mm` | mm | Copernicus ERA5-Land (`tp`) | Total precipitation accumulated over period. |
| `ndvi_mean` | -1 to +1 | Sentinel-2 L2A / Landsat SR | Normalized Difference Vegetation Index `(NIR - Red) / (NIR + Red)` after cloud masking (`SCL` or `QA_PIXEL`). |
| `vegetation_coverage_pct` | % (0–100) | Derived from NDVI | Percentage of valid vegetated pixels (`NDVI >= 0.30`) within the spatial unit. |
| `population_count` | persons | WorldPop 100m | Sum of WorldPop pixel counts intersecting the spatial unit. |
| `population_density_km2` | $\text{persons}/km^2$ | Derived | `population_count / cell_area_km2`. |
| `building_footprint_ratio` | 0–1 ratio | OpenStreetMap | Fraction of cell area covered by mapped OSM building footprints. |
| `road_density_km_km2` | $km/km^2$ | OpenStreetMap | Total mapped road centerline length divided by cell area. |
| `green_space_ratio` | 0–1 ratio | OpenStreetMap | Fraction of cell area intersecting mapped parks, forests, meadows, grass, recreation grounds. |
| `impervious_proxy_ratio` | 0–1 ratio | Derived (OSM + NDVI) | Conservative imperviousness proxy combining building + road footprint estimate and low-NDVI non-water area. |

## 2. Composite Analytical Indices (Transparent, Decomposable, 0–1 Normalized)

| Indicator | Components & Formula Basis | Interpretation |
|---|---|---|
| `heat_exposure_index` | Weighted min-max/robust normalized combination of `lst_celsius`, `lst_anomaly_vs_aoi`, and meteorological heat stress (`air_temp_2m_celsius`, `relative_humidity_pct`). | Quantifies physical thermal hazard intensity and meteorological stress. |
| `population_vulnerability_index` | Normalized `population_density_km2` + proximity deficit to green cooling spaces (and demographic vulnerability layers when uploaded/available; explicitly flagged when demographic age/income layers are absent). | Quantifies human exposure concentration and susceptibility. |
| `environmental_sensitivity_index` | Weighted normalized vegetation deficit (`1 - ndvi_norm`), `impervious_proxy_ratio`, and `building_footprint_ratio`. | Quantifies ecological/surface lack of evaporative and shading capacity. |
| `adaptation_potential_index` | Combines heat exposure, population density, vegetation deficit, and unbuilt/modifiable surface availability (`1 - building_footprint_ratio` for greening, roof/pavement ratio for cool surfaces). | Estimates structural room and multi-criteria urgency for intervention—**not** a guaranteed °C reduction. |
| `composite_vulnerability_index` | Configurable weighted sum $w_1 H + w_2 P + w_3 E$ (defaults: $0.40, 0.35, 0.25$). Always displayed alongside individual sub-indices and sensitivity bands. | Overall prioritization index; sensitive to user weight choices. |
