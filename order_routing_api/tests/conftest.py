"""Shared pytest fixtures."""

from pathlib import Path
from collections.abc import Iterator

from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.main import create_app


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    """Build a test client with an isolated temporary database path."""
    settings = Settings(db_path=str(tmp_path / "routing.db"), data_dir="data")
    with TestClient(create_app(settings)) as test_client:
        yield test_client
