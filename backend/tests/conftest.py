"""Pytest fixtures for isolated database and FastAPI TestClient."""

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

os.environ["APP_ENV"] = "test"
os.environ["TERRASIGNAL_DATA_MODE"] = "sample_pilot"
os.environ["JWT_SECRET_KEY"] = "test-only-jwt-secret-key-at-least-32-chars"


@pytest.fixture()
def test_settings(tmp_path: Path):
    from app.core.config import Settings

    s = Settings(
        app_env="test",
        database_url=f"sqlite:///{tmp_path / 'test_terrasignal.db'}",
        data_dir=tmp_path / "data",
        terrasignal_data_mode="sample_pilot",
        jwt_secret_key="test-only-jwt-secret-key-at-least-32-chars",
    )
    s.ensure_directories()
    return s


@pytest.fixture()
def client(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "api_test.db"
    data_dir = tmp_path / "data"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path}")
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("TERRASIGNAL_DATA_MODE", "sample_pilot")

    from app.core.config import get_settings

    get_settings.cache_clear()

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.db.session import Base, get_db
    from app.main import app

    test_engine = create_engine(
        f"sqlite:///{db_path}", connect_args={"check_same_thread": False}, future=True
    )
    TestSession = sessionmaker(bind=test_engine, autocommit=False, autoflush=False)
    Base.metadata.create_all(bind=test_engine)

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()
    get_settings.cache_clear()
