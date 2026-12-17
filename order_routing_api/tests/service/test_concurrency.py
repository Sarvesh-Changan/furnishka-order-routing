"""Threaded service invariants under concurrent requests and lifecycle changes."""

import random
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

from app.domain.models import Depot, Driver, LicenceClass, Truck, TruckStatus
from app.infra.db import connect
from app.infra.repositories import DriverRepository
from app.infra.seed import initialize_database
from app.config import Settings
from app.domain.errors import AssignmentNotFoundError, InvalidStateTransitionError
from app.services.routing_service import RoutingService
from app.services.assignment_service import AssignmentService
from tests.helpers import build_service, make_order


def _tiny_fleet() -> tuple[list[Driver], list[Truck]]:
    """Return three independent driver-truck pairs at one depot."""

    drivers = [Driver(f"D{i}", f"Driver {i}", LicenceClass.LMV, False, Depot.DEL,
                      0, True, 4.0) for i in range(3)]
    trucks = [Truck(f"T{i}", "van", 1000, 20, 5000, False, False,
                    Depot.DEL, TruckStatus.AVAILABLE) for i in range(3)]
    return drivers, trucks


def test_scarce_resources_race_reserves_each_once(tmp_path: Path) -> None:
    """Twenty requests competing for three pairs create exactly three reservations."""

    service, settings = build_service(tmp_path, *_tiny_fleet())
    barrier = Barrier(16)

    def route(index: int) -> str:
        if index < 16:
            barrier.wait(timeout=10)
        return service.route_order(make_order(f"RACE-{index}")).kind

    with ThreadPoolExecutor(max_workers=16) as pool:
        outcomes = list(pool.map(route, range(20)))
    assert outcomes.count("created") == 3
    assert outcomes.count("unroutable") == 17
    connection = connect(settings)
    try:
        duplicate_driver = connection.execute(
            "SELECT driver_id FROM assignments WHERE status='active' "
            "GROUP BY driver_id HAVING COUNT(*) > 1"
        ).fetchall()
        duplicate_truck = connection.execute(
            "SELECT truck_id FROM assignments WHERE status='active' "
            "GROUP BY truck_id HAVING COUNT(*) > 1"
        ).fetchall()
        assert duplicate_driver == duplicate_truck == []
    finally:
        connection.close()


def test_same_id_retry_storm_returns_one_assignment(tmp_path: Path) -> None:
    """Ten concurrent retries share one created assignment ID."""

    service, settings = build_service(tmp_path, *_tiny_fleet())
    barrier = Barrier(10)

    def route(_: int):
        barrier.wait(timeout=10)
        return service.route_order(make_order("SAME-ID"))

    with ThreadPoolExecutor(max_workers=10) as pool:
        outcomes = list(pool.map(route, range(10)))
    assert [item.kind for item in outcomes].count("created") == 1
    assert [item.kind for item in outcomes].count("replayed") == 9
    assert len({item.assignment.id for item in outcomes}) == 1
    connection = connect(settings)
    try:
        assert connection.execute("SELECT COUNT(*) FROM assignments").fetchone()[0] == 1
    finally:
        connection.close()


def test_mixed_route_cancel_complete_preserves_hours_and_reservations(tmp_path: Path) -> None:
    """Concurrent lifecycle operations preserve active uniqueness and hour totals."""

    settings = Settings(db_path=str(tmp_path / "seeded.db"), data_dir="data")
    initialize_database(settings)
    service = RoutingService(settings)
    lifecycle = AssignmentService(settings)
    connection = connect(settings)
    try:
        drivers = DriverRepository(connection).list_all()
    finally:
        connection.close()
    initial_hours = {driver.driver_id: driver.hours_driven_today for driver in drivers}
    def work(index: int) -> None:
        generator = random.Random(index)
        order_id = f"MIX-{generator.randrange(8)}"
        operation = generator.choice(("route", "route", "cancel", "complete"))
        if operation == "route":
            service.route_order(make_order(order_id))
        elif operation == "cancel":
            try:
                lifecycle.cancel(order_id)
            except (AssignmentNotFoundError, InvalidStateTransitionError):
                pass
        else:
            try:
                lifecycle.complete(order_id)
            except (AssignmentNotFoundError, InvalidStateTransitionError):
                pass

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(work, range(64)))
    connection = connect(settings)
    try:
        assert connection.execute(
            "SELECT COUNT(*) FROM (SELECT driver_id FROM assignments WHERE status='active' "
            "GROUP BY driver_id HAVING COUNT(*) > 1)"
        ).fetchone()[0] == 0
        assert connection.execute(
            "SELECT COUNT(*) FROM (SELECT truck_id FROM assignments WHERE status='active' "
            "GROUP BY truck_id HAVING COUNT(*) > 1)"
        ).fetchone()[0] == 0
        for driver_id, initial in initial_hours.items():
            completed_hours = connection.execute(
                "SELECT COALESCE(SUM(est_hours),0) FROM assignments "
                "WHERE driver_id=? AND status='completed'", (driver_id,)
            ).fetchone()[0]
            actual = connection.execute(
                "SELECT hours_driven_today FROM drivers WHERE driver_id=?", (driver_id,)
            ).fetchone()[0]
            assert actual == initial + completed_hours
    finally:
        connection.close()


def test_busy_database_maps_and_recovers(tmp_path: Path) -> None:
    """A held write lock raises DatabaseBusyError and later requests work."""

    from app.domain.errors import DatabaseBusyError
    import pytest

    service, settings = build_service(tmp_path, *_tiny_fleet(), timeout_ms=100)
    locker = connect(settings)
    try:
        locker.execute("BEGIN IMMEDIATE")
        with pytest.raises(DatabaseBusyError):
            service.route_order(make_order("BUSY"))
    finally:
        locker.execute("ROLLBACK")
        locker.close()
    assert service.route_order(make_order("BUSY")).kind == "created"
