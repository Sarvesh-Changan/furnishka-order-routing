"""Database persistence, restart safety, and startup failure tests."""

from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.infra.csv_loader import DataFileError
from app.infra.db import connect
from app.infra.repositories import AssignmentRepository
from app.main import create_app
from app.services.routing_service import RoutingService
from tests.api.test_validation import valid_payload
from tests.helpers import make_order


def test_assignments_hours_and_driver_edits_survive_restarts(tmp_path: Path) -> None:
    """A new app on the same DB preserves completed work and modified driver values."""

    settings = Settings(db_path=str(tmp_path / "persistent.db"), data_dir="data")
    with TestClient(create_app(settings)) as client:
        payload = valid_payload("RESTART-COMPLETE")
        assert client.post("/orders/route", json=payload).status_code == 201
        assert client.post(f"/assignments/{payload['order_id']}/complete").status_code == 200
        completed = client.get(f"/assignments/{payload['order_id']}").json()
        driver_id = completed["driver"]["driver_id"]
        hours = client.get("/drivers").json()["items"]
        stored_hours = next(item["hours_driven_today"] for item in hours
                            if item["driver_id"] == driver_id)

    connection = connect(settings)
    try:
        connection.execute("UPDATE drivers SET rating=2.2 WHERE driver_id=?", (driver_id,))
    finally:
        connection.close()

    with TestClient(create_app(settings)) as restarted:
        assert restarted.get(f"/assignments/{payload['order_id']}").json()["status"] == "completed"
        fleet = restarted.get("/drivers").json()["items"]
        modified = next(item for item in fleet if item["driver_id"] == driver_id)
        assert modified["rating"] == 2.2
        assert modified["hours_driven_today"] == stored_hours


def test_startup_fails_fast_when_csv_directory_is_missing(tmp_path: Path) -> None:
    """A missing data directory fails app startup with a clear file error."""

    settings = Settings(db_path=str(tmp_path / "missing.db"),
                         data_dir=str(tmp_path / "no-csvs"))
    with pytest.raises(DataFileError, match="drivers.csv"):
        with TestClient(create_app(settings)):
            pass


def test_exception_after_insert_rolls_back_and_resources_remain_free(tmp_path: Path,
                                                                      monkeypatch) -> None:
    """An exception after an inserted reservation leaves no row or busy resource."""

    settings = Settings(db_path=str(tmp_path / "rollback.db"), data_dir="data")
    from app.infra.seed import initialize_database

    initialize_database(settings)
    service = RoutingService(settings)
    original = AssignmentRepository.insert

    def insert_then_fail(self, *args, **kwargs):
        original(self, *args, **kwargs)
        raise RuntimeError("failure after assignment insert")

    monkeypatch.setattr(AssignmentRepository, "insert", insert_then_fail)
    with pytest.raises(RuntimeError, match="failure after assignment insert"):
        service.route_order(make_order("ROLLBACK"))
    connection = connect(settings)
    try:
        assert connection.execute("SELECT COUNT(*) FROM assignments").fetchone()[0] == 0
    finally:
        connection.close()
    monkeypatch.setattr(AssignmentRepository, "insert", original)
    assert service.route_order(make_order("ROLLBACK")).kind == "created"
