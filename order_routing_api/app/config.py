"""Environment-based application settings."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    """Runtime settings for the Order Routing API."""

    db_path: str = "var/routing.db"
    data_dir: str = "data"
    log_level: str = "INFO"


def get_settings() -> Settings:
    """Read application settings from environment variables."""
    return Settings(
        db_path=os.getenv("DB_PATH", "var/routing.db"),
        data_dir=os.getenv("DATA_DIR", "data"),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
    )
