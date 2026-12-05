# TerraSignal Deployment & Operations Guide

## 1. Deployment Architecture

TerraSignal uses a three-service Docker architecture:
- `db`: `postgis/postgis:16-3.4-alpine` (PostgreSQL 16 + PostGIS 3.4)
- `backend`: Python 3.11 FastAPI + GDAL/Rasterio/Xarray/Scikit-learn/LightGBM/XGBoost/SHAP
- `frontend`: Node 20 Vite build served via `nginx:1.27-alpine` with `/api/` reverse-proxied to `backend:8000`

## 2. Low-Cost Hosting Recommendations

Because TerraSignal handles geospatial raster libraries (`GDAL`/`rasterio`) and PostGIS, suitable low-cost hosting options include:
- **Single VPS (Hetzner CX22 / DigitalOcean / Linode, 2 vCPU / 4 GB RAM)**: Run `docker compose up -d` behind Caddy or Nginx with automated TLS.
- **Managed Split (Render / Railway / Fly.io + Supabase/Neon PostGIS)**: Host the backend container (minimum 1–2 GB RAM for raster & SHAP processing) and frontend static bundle on Cloudflare Pages or Vercel.

> External data providers (USGS/Planetary Computer, Copernicus CDS, Overpass API) enforce rate limits and require free registration accounts for live API access. Keep AOIs focused (pilot urban extents $\le 1.0^\circ \times 1.0^\circ$) to remain within public quota limits.

## 3. Production Hardening Checklist

1. Set `APP_ENV=production` and generate a cryptographically random `JWT_SECRET_KEY` (at least 32 characters).
2. Restrict `CORS_ORIGINS` to your production HTTPS origin(s).
3. Configure `TERRASIGNAL_DATA_MODE=live_api` and populate provider credentials in `.env` (never commit `.env`).
4. Run database migrations via `alembic upgrade head`.
5. Monitor `/health` for database connectivity and active runtime mode.
