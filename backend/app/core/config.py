"""Application configuration and runtime settings."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "TerraSignal"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    debug: bool = False
    log_level: str = "INFO"

    # Security
    jwt_secret_key: str = Field(
        default="dev-only-insecure-secret-change-in-production-32chars",
        min_length=16,
    )
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 720

    # Database
    database_url: str = "sqlite:///./data/terrasignal_dev.db"

    # CORS
    cors_origins: str = "http://localhost:5173,http://localhost:3000,http://localhost:8080"

    # Data pipeline & storage
    terrasignal_data_mode: Literal["live_api", "sample_pilot"] = "sample_pilot"
    data_dir: Path = Path("./data")
    max_upload_size_mb: int = 50
    rate_limit_per_minute: int = 120

    # Provider credentials (read exclusively from env, never exposed to frontend)
    usgs_m2m_username: str = ""
    usgs_m2m_token: str = ""
    planetary_computer_api_key: str = ""
    cdsapi_url: str = "https://cds.climate.copernicus.eu/api"
    cdsapi_key: str = ""
    cdse_client_id: str = ""
    cdse_client_secret: str = ""
    overpass_api_url: str = "https://overpass-api.de/api/interpreter"

    @field_validator("cors_origins")
    @classmethod
    def _strip_origins(cls, value: str) -> str:
        return ",".join(item.strip() for item in value.split(",") if item.strip())

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def processed_dir(self) -> Path:
        return self.data_dir / "processed"

    @property
    def models_dir(self) -> Path:
        return self.data_dir / "models"

    @property
    def reports_dir(self) -> Path:
        return self.data_dir / "reports"

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")

    def ensure_directories(self) -> None:
        for path in (
            self.data_dir,
            self.raw_dir,
            self.processed_dir,
            self.models_dir,
            self.reports_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_directories()
    return settings
