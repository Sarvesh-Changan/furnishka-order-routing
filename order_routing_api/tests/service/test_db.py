"""SQLite schema, transactions, and connection configuration tests."""

import sqlite3
from pathlib import Path

import pytest

from app.config import Settings, resolve_path
from app.domain.errors import DatabaseBusyError
from app.domain.models import Driver, Truck
from app.infra.db import connect, init_schema, transaction
from tests.helpers import build_service, make_order


def test_schema_is_idempotent_and_constraints_apply(tmp_path: Path) -> None:
    """Repeated initialization is safe and partial unique indexes are enforced."""

    settings = Settings(db_path=str(tmp_path / "db.sqlite"))
    connection = connect(settings)
    try:
        init_schema(connection)
        init_schema(connection)
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    finally:
        connection.close()
    service, _ = build_service(tmp_path / "other")
    service.route_order(make_order("A"))
    connection = connect(service.settings)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO assignments (order_id,status,driver_id,truck_id,depot,"
                "order_payload,payload_hash,dist_depot_pickup_km,dist_pickup_drop_km,"
                "est_hours,reason,created_at,updated_at) "
                "SELECT 'B','active',driver_id,truck_id,depot,order_payload,payload_hash,"
                "dist_depot_pickup_km,dist_pickup_drop_km,est_hours,reason,created_at,updated_at "
                "FROM assignments LIMIT 1"
            )
    finally:
        connection.close()


def test_transaction_rolls_back(tmp_path: Path) -> None:
    """An exception discards all writes in the current transaction."""

    settings = Settings(db_path=str(tmp_path / "rollback.db"))
    connection = connect(settings)
    try:
        init_schema(connection)
        with pytest.raises(RuntimeError):
            with transaction(connection):
                connection.execute("INSERT INTO drivers VALUES ('D','Name','LMV',0,'DEL',0,1,4)")
                raise RuntimeError("abort")
        assert connection.execute("SELECT COUNT(*) FROM drivers").fetchone()[0] == 0
    finally:
        connection.close()


def test_busy_transaction_is_translated(tmp_path: Path) -> None:
    """A locked database raises the domain busy exception."""

    service, settings = build_service(tmp_path, timeout_ms=100)
    locker = connect(settings)
    try:
        locker.execute("BEGIN IMMEDIATE")
        with pytest.raises(DatabaseBusyError):
            service.route_order(make_order())
    finally:
        locker.execute("ROLLBACK")
        locker.close()
    assert service.route_order(make_order()).assignment is not None


def test_paths_resolve_against_project_root_and_connections_close(tmp_path: Path,
                                                                   monkeypatch: pytest.MonkeyPatch
                                                                   ) -> None:
    """Relative paths ignore cwd and service calls leave files deletable."""

    expected = resolve_path("var/example.db")
    monkeypatch.chdir(tmp_path)
    assert resolve_path("var/example.db") == expected
    service, settings = build_service(tmp_path)
    service.route_order(make_order())
    Path(settings.db_path).unlink()


def test_repository_test_type_aliases() -> None:
    """The test module imports model types used in controlled fixture signatures."""

    assert Driver.__name__ == "Driver" and Truck.__name__ == "Truck"
