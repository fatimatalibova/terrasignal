# TerraSignal Scientific Methodology & Dataset Citations

## 1. Research Questions Addressed

1. **Spatial Surface Heat Intensity**: Identified via QA-cleared USGS Landsat Collection 2 Level-2 `ST_B10` Land Surface Temperature (°C) aggregated to metric UTM grid cells.
2. **Surface Cover & Built Density Relationships**: Quantified via Pearson $r$ and Spearman $\rho$ correlations between `lst_celsius` and Sentinel-2 `ndvi_mean`, OSM `building_footprint_ratio`, `road_density_km_km2`, `green_space_ratio`, and `impervious_proxy_ratio`.
3. **Combined Exposure & Population Vulnerability**: Evaluated by pairing `heat_exposure_index` with `population_vulnerability_index` (WorldPop 100m sums + green-space deficit) while keeping each sub-index separately inspectable.
4. **Historical Recurring Heat Patterns**: Multi-date seasonal aggregation (`spring`, `summer`, `autumn`, `winter`) tracks persistence of P90 thermal hotspots and Isolation Forest anomalies across years.
5. **Budget-Constrained Intervention Prioritization**: Multi-Criteria Decision Analysis (MCDA) evaluates candidate interventions using heat exposure, population exposure, vegetation deficit, and physical feasibility.
6. **Model Stability Across Space and Time**: Evaluated via Spatial Block Cross-Validation (`GroupKFold`) and chronological holdouts plus composite weight sensitivity analysis.

---

## 2. Authoritative Dataset Citations

1. **USGS Landsat Collection 2 Level-2 Science Products**:
   - U.S. Geological Survey (USGS). *Landsat Collection 2 Level-2 Surface Temperature (`ST_B10`) & Surface Reflectance (`SR_B4`, `SR_B5`)*. https://www.usgs.gov/landsat-missions/landsat-collection-2-surface-temperature
   - Scaling: $T_{\text{K}} = 0.00341802 \cdot \text{DN} + 149.0$, $T_{\text{C}} = T_{\text{K}} - 273.15$.
   - Quality Mask: `QA_PIXEL` bits 0 (Fill), 1 (Dilated Cloud), 2 (Cirrus), 3 (Cloud), 4 (Cloud Shadow), and 5 (Snow).
2. **Copernicus Climate Data Store (CDS) — ERA5-Land**:
   - Muñoz Sabater, J. (2019): *ERA5-Land hourly/monthly data from 1950 to present*. Copernicus Climate Change Service (C3S) Climate Data Store (CDS). https://cds.climate.copernicus.eu/
   - Relative Humidity derivation (Magnus-Tetens):
     $$\text{RH} = 100 \cdot \frac{\exp\left(\frac{17.625 \, T_d}{243.04 + T_d}\right)}{\exp\left(\frac{17.625 \, T_a}{243.04 + T_a}\right)}$$
3. **WorldPop Gridded Population Counts**:
   - WorldPop (School of Geography and Environmental Science, University of Southampton). *Global High Resolution Population Denominators Project (100m)*. https://www.worldpop.org/ (CC BY 4.0).
4. **OpenStreetMap Urban Morphology**:
   - OpenStreetMap contributors. *Buildings, Highway Networks, Leisure Parks, and Green Landuse via Overpass API*. https://www.openstreetmap.org/ (ODbL 1.0).
5. **Copernicus Sentinel-2 L2A**:
   - European Space Agency (ESA) / Copernicus Data Space Ecosystem. *Sentinel-2 MSI Level-2A Surface Reflectance (`B04`, `B08`) & Scene Classification Layer (`SCL`)*. https://dataspace.copernicus.eu/
   - Cloud/shadow masking removes `SCL` classes `{0, 1, 3, 8, 9, 10}`.

---

## 3. Analytical Assumptions & Limitations

- **Radiometric vs. Air Temperature**: Landsat LST measures surface skin radiance under clear-sky daytime overpass conditions (~10:30–11:00 local solar time), which can exceed 2m air temperature by 5–18 °C on dry impervious surfaces.
- **Demographic Vulnerability Scope**: Unless municipal age/income census layers are explicitly joined, `population_vulnerability_index` captures population concentration and green cooling-space access deficit—not socioeconomic or age fragility.
- **Observational Correlation vs. Intervention Causation**: High negative correlation between NDVI and LST does not imply a linear universal cooling constant per planted tree; microclimate outcomes depend on species, irrigation, canyon geometry, and synoptic meteorology.
