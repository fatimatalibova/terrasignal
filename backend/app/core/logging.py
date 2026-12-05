"""Structured logging setup for TerraSignal."""

import logging
import sys
from typing import Any


def configure_logging(level: str = "INFO") -> None:
    """Configure consistent application-wide logging."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S%z",
    )
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    root = logging.getLogger()
    root.setLevel(numeric_level)
    root.handlers.clear()
    root.addHandler(handler)

    # Quiet noisy third-party loggers
    for noisy in ("urllib3", "rasterio", "fiona", "matplotlib"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)


def sanitize_log_context(payload: dict[str, Any]) -> dict[str, Any]:
    """Redact secret-like keys before logging structured context."""
    redacted_keys = {"password", "hashed_password", "token", "secret", "api_key", "key"}
    return {
        k: ("[REDACTED]" if any(r in k.lower() for r in redacted_keys) else v)
        for k, v in payload.items()
    }
