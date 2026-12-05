# TerraSignal — Geospatial AI Platform for Urban Heat Risk Intelligence

TerraSignal is a full-stack geospatial AI and climate adaptation decision-support platform that integrates satellite thermal imagery, vegetation reflectance, meteorological reanalysis, gridded population counts, and urban morphology into a transparent, reproducible analytical workflow.

> **Scientific Integrity Guarantee**: TerraSignal strictly distinguishes Land Surface Temperature (LST), near-surface 2m air temperature, heat exposure, population vulnerability, environmental sensitivity, and adaptation potential. It never treats observational correlation as causation and clearly badges `sample_pilot` mode vs. `live_api` mode.

---

## Key Capabilities

- **Authoritative Multi-Source Ingestion (`backend/app/ingestion/`)**:
  - **USGS Landsat Collection 2 Level-2** (`ST_B10`, `SR_B4`, `SR_B5`, `QA_PIXEL` cloud/shadow bitmasking, official `0.00341802 * DN + 149.0 - 273.15` °C scaling).
  - **Copernicus Sentinel-2 L2A** (`B04`, `B08`, `SCL` cloud/shadow masking, calibrated NDVI).
  - **Copernicus CDS ERA5-Land** (`t2m`, `d2m`, `u10`, `v10`, `tp`, `ssrd`, Magnus-Tetens derived relative humidity).
  - **WorldPop 100m** population counts (sum-conserving zonal aggregation).
  - **OpenStreetMap Overpass** buildings, road networks, and green spaces.
- **Geospatial Processing & Transparent Vulnerability (`backend/app/analytics/`)**:
  - Auto-selected local UTM metric grid generation (`EPSG:326xx` / `327xx`).
  - Exploratory Data Analysis (descriptive statistics, missingness, seasonal trends, Pearson/Spearman correlations, K-Means/DBSCAN clustering, Isolation Forest thermal anomaly detection).
  - Decomposed vulnerability indices with configurable weights and automated Spearman/Jaccard sensitivity analysis.
- **Spatial-Temporal Machine Learning (`backend/app/ml/`)**:
  - Random Forest, LightGBM, and XGBoost with **Spatial Block Cross-Validation** (`GroupKFold`) + **Chronological Holdout** to prevent spatial leakage.
  - Benchmarked against deterministic mean persistence and Ridge linear baselines.
  - SHAP (`TreeExplainer`) global and per-cell feature attributions + 95% residual intervals.
- **Adaptation Decision Intelligence (`backend/app/decisions/`)**:
  - Multi-criteria prioritization for Urban Tree Planting, Green Corridors, Park Development, Shaded Public Spaces, and Cool-Surface Interventions under optional budget constraints.
- **Web Intelligence Platform (`frontend/`)**:
  - React + TypeScript + Vite + Tailwind CSS + MapLibre GL JS + Apache ECharts across 9 workspaces: Executive Overview, Interactive Risk Map, Environmental Explorer, Heat Vulnerability, AI Prediction Lab, Adaptation Planner, Reports & Exports (`PDF`, `GeoJSON`, `CSV`, `JSON`), Data Sources & Methodology, and Settings & Workspace.

---

## Repository Structure

```text
terrasignal/
├── ARCHITECTURE.md                  # System architecture, Mermaid diagram & trade-offs
├── docker-compose.yml               # PostGIS + FastAPI backend + Nginx/React frontend
├── .env.example                     # Credential and runtime configuration template
├── docs/
│   ├── DATA_DICTIONARY.md           # Physical units, formulas & indicator definitions
│   ├── METHODOLOGY.md               # Research questions, citations & assumptions
│   ├── MODEL_EVALUATION.md          # Validation protocol, metrics & limitations
│   └── DEPLOYMENT.md                # Local, Docker & low-cost cloud deployment guide
├── backend/
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── requirements.txt
│   ├── alembic/                     # Database schema migrations
│   ├── app/
│   │   ├── core/                    # Config, JWT security, rate limiting, logging
│   │   ├── db/                      # SQLAlchemy + GeoAlchemy2 PostGIS models
│   │   ├── ingestion/               # Provider clients + sample_pilot raw file generator
│   │   ├── analytics/               # UTM grid, zonal stats, EDA, vulnerability & sensitivity
│   │   ├── ml/                      # Spatial-temporal ML, baselines, SHAP & model registry
│   │   ├── decisions/               # MCDA intervention optimizer
│   │   ├── schemas/                 # Pydantic v2 API contracts
│   │   ├── services/                # Job orchestration, PDF/GeoJSON reports, pilot bootstrap
│   │   └── api/                     # FastAPI REST endpoints
│   └── tests/                       # Unit, geospatial, ML, and API E2E tests
└── frontend/
    ├── Dockerfile
    ├── nginx.conf
    ├── package.json
    └── src/
        ├── api/                     # Typed API client
        ├── context/                 # Workspace & auth state
        ├── components/              # AppShell, EChartBox, UI primitives
        ├── pages/                   # 9 application pages + Login
        └── test/                    # Vitest component tests
```

---

## Quick Start (Docker Compose with PostGIS)

1. Copy the environment template:
   ```bash
   cp .env.example .env
   ```
   *(Update `JWT_SECRET_KEY` before any non-local deployment.)*

2. Launch PostgreSQL+PostGIS, FastAPI backend, and React frontend:
   ```bash
   docker compose up --build
   ```

3. Open the platform:
   - **Frontend UI**: `http://localhost:8080`
   - **Backend OpenAPI Docs**: `http://localhost:8000/docs`
   - **Health Check**: `http://localhost:8000/health`

In `TERRASIGNAL_DATA_MODE=sample_pilot` (default for safe local evaluation), TerraSignal automatically initializes the **Madrid Centro-Sur Pilot** workspace (`analyst@terrasignal.org` / `TerraSignal2026!`) and executes the full raw-file scaling, QA bitmasking, zonal aggregation, Random Forest baseline-benchmarked training, and initial adaptation scenario.

---

## Local Development Setup (Without Docker)

### Backend
```bash
cd backend
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

### Frontend
```bash
cd frontend
npm install
npm run dev
```

### Running Tests
```bash
# Backend unit, geospatial, ML, and API integration tests
cd backend
pytest -v

# Frontend component & TypeScript checks
cd frontend
npm run lint
npm test
```

---

## Obtaining Live External Data Credentials (`live_api` mode)

When switching `TERRASIGNAL_DATA_MODE=live_api` in `.env`, configure:
1. **USGS / Planetary Computer STAC (Landsat C2 L2)**: Register at [USGS ERS](https://ers.cr.usgs.gov/) or set `PLANETARY_COMPUTER_API_KEY`.
2. **Copernicus Climate Data Store (ERA5-Land)**: Register at [cds.climate.copernicus.eu](https://cds.climate.copernicus.eu/), accept the ERA5-Land license terms, and set `CDSAPI_KEY`.
3. **Copernicus Data Space Ecosystem (Sentinel-2 L2A)**: Register at [dataspace.copernicus.eu](https://dataspace.copernicus.eu/) and configure `CDSE_CLIENT_ID` and `CDSE_CLIENT_SECRET` (or `PLANETARY_COMPUTER_API_KEY`).
4. **WorldPop & OpenStreetMap Overpass**: Publicly accessible without API keys (subject to fair-use rate limits; keep AOI bounding boxes focused).

---

## License

Released under the [MIT License](LICENSE). External datasets remain governed by their respective provider licenses (USGS Public Domain, Copernicus CC-BY equivalent, WorldPop CC BY 4.0, OpenStreetMap ODbL 1.0).
