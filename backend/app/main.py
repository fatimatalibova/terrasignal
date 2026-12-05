"""TerraSignal FastAPI application entrypoint."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.routes import router as api_v1_router
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.db.session import SessionLocal, engine, init_db
from app.ingestion.base import CredentialsRequiredError, DataValidationError, IngestionError
from app.services.bootstrap import bootstrap_sample_pilot_workspace

settings = get_settings()
configure_logging(settings.log_level)
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.ensure_directories()
    init_db()
    if settings.app_env != "test":
        db = SessionLocal()
        try:
            bootstrap_sample_pilot_workspace(db, settings)
        finally:
            db.close()
    logger.info("TerraSignal backend ready (mode=%s)", settings.terrasignal_data_mode)
    yield


app = FastAPI(
    title="TerraSignal Geospatial AI API",
    version="0.1.0",
    description=(
        "Urban heat risk intelligence, transparent vulnerability modeling, "
        "spatial-temporal machine learning, and climate adaptation planning."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(CredentialsRequiredError)
async def handle_credentials_error(_request: Request, exc: CredentialsRequiredError):
    return JSONResponse(
        status_code=424,
        content={
            "error": "credentials_required",
            "provider": exc.provider,
            "missing_vars": exc.missing_vars,
            "instructions": exc.instructions,
        },
    )


@app.exception_handler(DataValidationError)
async def handle_validation_error(_request: Request, exc: DataValidationError):
    return JSONResponse(status_code=422, content={"error": "data_validation_failed", "detail": str(exc)})


@app.exception_handler(IngestionError)
async def handle_ingestion_error(_request: Request, exc: IngestionError):
    return JSONResponse(status_code=502, content={"error": "ingestion_error", "detail": str(exc)})


@app.get("/health")
def health_check():
    db_ok = False
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    return {
        "status": "ok" if db_ok else "degraded",
        "database": "connected" if db_ok else "error",
        "data_mode": settings.terrasignal_data_mode,
    }


app.include_router(api_v1_router)
