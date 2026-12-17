"""Environment-based application settings."""

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def resolve_path(path: str | Path) -> Path:
    """Resolve a configured path against the project root unless it is absolute."""

    candidate = Path(path)
    return candidate if candidate.is_absolute() else PROJECT_ROOT / candidate


@dataclass(frozen=True)
class Settings:
    """Runtime settings for the Order Routing API."""

    db_path: str = "var/routing.db"
    data_dir: str = "data"
    log_level: str = "INFO"
    db_busy_timeout_ms: int = 5000


def get_settings() -> Settings:
    """Read application settings from environment variables."""
    return Settings(
        db_path=os.getenv("DB_PATH", "var/routing.db"),
        data_dir=os.getenv("DATA_DIR", "data"),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        db_busy_timeout_ms=int(os.getenv("DB_BUSY_TIMEOUT_MS", "5000")),
    )
