# TerraSignal System Architecture & Design Trade-offs

## 1. Architectural Overview

TerraSignal is a modular Geospatial AI platform for urban heat risk intelligence and climate adaptation planning. It separates concerns across five distinct layers:

1. **Data Acquisition & Provenance Layer (`backend/app/ingestion/`)**
   - Independent provider clients for USGS Landsat Collection 2 Level-2, Copernicus CDS (ERA5-Land), WorldPop, OpenStreetMap (Overpass), and Sentinel-2 L2A.
   - Enforces physical scaling factors, bitmask QA filtering, CRS validation, and strict provenance logging.
   - Persists raw downloads under `data/raw/<provider>/<aoi_id>/` and calibrated datasets under `data/processed/<aoi_id>/`.

2. **Geospatial Processing & Analytics Engine (`backend/app/analytics/`)**
   - Reprojects heterogeneous rasters and vector layers into a unified metric CRS (auto-selected UTM zone based on AOI centroid).
   - Performs zonal aggregation onto standardized analysis cells (regular metric grid + optional administrative/neighborhood polygons).
   - Computes separate, non-interchangeable indicators: Land Surface Temperature (LST), Near-Surface Air Temperature ($T_{2m}$), Heat Exposure, Population Vulnerability, Environmental Sensitivity, and Adaptation Potential.
   - Runs Exploratory Data Analysis (EDA), seasonal/annual trends, Spearman/Pearson correlations, Moran's I spatial autocorrelation / Getis-Ord $G_i^*$ or K-Means/DBSCAN clustering, Isolation Forest anomaly detection, and multi-weight sensitivity analysis.

3. **AI / Machine Learning Engine (`backend/app/ml/`)**
   - Strictly separates **descriptive risk mapping** from **predictive modeling**.
   - Supports Random Forest, XGBoost, and LightGBM regressors/classifiers with spatial block cross-validation and chronological holdouts to prevent spatial and temporal leakage.
   - Benchmarks every model against deterministic persistence and linear OLS baselines using MAE, RMSE, $R^2$, and F1/ROC-AUC (for high-heat-risk classification).
   - Generates global and local SHAP attributions and persists versioned model artifacts + training metadata + limitation disclosures.

4. **Adaptation Decision Intelligence (`backend/app/decisions/`)**
   - Evaluates candidate interventions: Urban Tree Planting, Green Corridors, Park Development, Shaded Public Spaces, and Cool-Surface Interventions.
   - Ranks spatial units via a transparent, user-configurable Multi-Criteria Decision Analysis (MCDA) engine with budget constraints, feasibility masks, and rank-explanation breakdowns.
   - Explicitly guards against unsupported causal claims (no fabricated °C cooling guarantees or dollar savings without empirical intervention-effect inputs).

5. **Application & Presentation Layer (`backend/app/api/` + `frontend/`)**
   - FastAPI REST API with JWT authentication, RBAC-ready user scoping, PostgreSQL + PostGIS spatial storage, Alembic migrations, and background job execution.
   - React + TypeScript + Vite + Tailwind CSS + MapLibre GL JS + Apache ECharts SPA with 9 dedicated analytical workspaces.

---

## 2. Architecture Diagram

```mermaid
flowchart TB
    subgraph Sources["Authoritative External Data Sources"]
        L8["USGS Landsat C2 L2<br/>(ST_B10, SR_B4/B5, QA_PIXEL)"]
        S2["Sentinel-2 L2A<br/>(B04, B08, SCL)"]
        ERA["Copernicus CDS ERA5-Land<br/>(T2m, Td2m, u10/v10, SSRD, TP)"]
        WP["WorldPop<br/>(100m Population Grid)"]
        OSM["OpenStreetMap Overpass<br/>(Buildings, Roads, Landuse, Parks)"]
    end

    subgraph Ingestion["Data Engineering Pipeline"]
        ING["Provider Clients &<br/>Credential / Mode Guard"]
        CAL["Physical Scaling, QA Masking<br/>& Unit Normalization"]
        RAW[("Raw Cache<br/>data/raw/")]
        PROC[("Processed GeoTIFF / NetCDF<br/>data/processed/")]
    end

    subgraph Core["Analytics, ML & Decision Core"]
        ZON["CRS Harmonization &<br/>Zonal Aggregation"]
        EDA["EDA, Vulnerability Decomposition<br/>& Sensitivity Engine"]
        ML["Spatial-Temporal ML<br/>(RF / XGB / LGBM + SHAP)"]
        OPT["MCDA Adaptation<br/>Prioritization Engine"]
    end

    subgraph Persistence["PostgreSQL + PostGIS"]
        PG[("Users, Projects, AOIs,<br/>Dataset Provenance, Jobs,<br/>Indicators, Models, Scenarios")]
    end

    subgraph Web["FastAPI + React Platform"]
        API["FastAPI REST + Auth +<br/>Background Job Runner"]
        UI["React + TypeScript + Tailwind<br/>MapLibre GL + ECharts (9 Pages)"]
    end

    Sources --> ING --> RAW
    ING --> CAL --> PROC
    PROC --> ZON --> PG
    ZON --> EDA --> PG
    PG --> ML --> PG
    PG --> OPT --> PG
    PG <--> API <--> UI
```

---

## 3. Major Architectural Decisions & Trade-offs

### Decision 1: File-Backed Rasters + PostGIS Vector/Indicator Grid (vs. In-Database PostGIS Rasters)
- **Choice**: Store calibrated GeoTIFF and NetCDF arrays on filesystem/object storage (`data/processed/`) and store metadata, provenance, spatial grid geometries, and aggregated zonal statistics in PostGIS.
- **Trade-offs**:
  - *Pros*: Native compatibility with `rasterio`, `xarray`, and `rioxarray`; avoids PostgreSQL WAL bloat and slow backups; enables fast cloud-optimized GeoTIFF streaming or tile rendering.
  - *Cons*: Requires keeping filesystem paths and database `dataset_records` synchronized via checksums and cleanup jobs.

### Decision 2: Auto-UTM Metric Grid vs. Fixed Global Grid (H3)
- **Choice**: Harmonize each AOI into its local UTM projected CRS (meters) for area, distance, and raster resampling (`250m` default analysis cell), while storing WGS84 (`EPSG:4326`) geometries in PostGIS `Geometry(..., srid=4326)` for GeoJSON/MapLibre interoperability.
- **Trade-offs**:
  - *Pros*: Exact area/density calculations (buildings $/km^2$, green space $m^2$) without latitude distortion.
  - *Cons*: Cross-city multi-AOI comparisons require joining on standardized indicator definitions rather than shared H3 cell IDs.

### Decision 3: Strict Separation of Real-API Mode and `sample_pilot` Mode
- **Choice**: Live connectors validate credentials (`USGS_TOKEN`, `CDSAPI_KEY`, etc.) and fail explicitly with actionable guidance when missing. A dedicated, clearly labeled `TERRASIGNAL_DATA_MODE=sample_pilot` runs the **exact same physical scaling, QA bitmasking, NetCDF parsing, and zonal aggregation code** on deterministic, physically realistic pilot files (raw scaled integers + QA masks, not pre-baked summary numbers).
- **Trade-offs**:
  - *Pros*: Never misleads users with fabricated live telemetry while allowing immediate end-to-end verification, testing, and demo execution without paid/throttled external API keys.
  - *Cons*: Requires generating and maintaining realistic pilot raster/NetCDF/OSM fixtures on disk.

### Decision 4: Spatial Block + Chronological Validation vs. Random K-Fold
- **Choice**: Use spatial checkerboard/cluster blocking (`GroupKFold` over spatial blocks) and chronological splits for predictive evaluation.
- **Trade-offs**:
  - *Pros*: Prevents spatial autocorrelation leakage (adjacent pixels having near-identical LST and land cover inflating $R^2$).
  - *Cons*: Reported validation metrics are noticeably lower (more conservative and scientifically honest) than random K-fold splits.

### Decision 5: Background Task Runner Abstraction (FastAPI ThreadPool/ProcessPool + Optional Celery)
- **Choice**: Implement a persistent `ProcessingJob` state machine in the database executed via an async worker pool (`JobRunner`) with optional Celery/Redis worker support in Docker.
- **Trade-offs**:
  - *Pros*: Works out-of-the-box with zero external broker overhead in lightweight single-container deployments while scaling cleanly to distributed Celery workers.
  - *Cons*: In-process workers restart if the API container restarts mid-job (mitigated by marking interrupted `running` jobs as `failed` on startup).
