"""Shared pytest fixtures."""

from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.main import create_app


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    """Build a test client with an isolated temporary database path."""
    settings = Settings(db_path=str(tmp_path / "routing.db"), data_dir="data")
    return TestClient(create_app(settings))
