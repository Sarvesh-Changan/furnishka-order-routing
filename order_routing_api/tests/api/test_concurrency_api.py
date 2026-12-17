"""HTTP-level threaded retry and resource reservation tests."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from fastapi.testclient import TestClient

from app.config import Settings
from app.domain.models import Depot, Driver, LicenceClass, Truck, TruckStatus
from app.infra.db import connect
from app.infra.repositories import DriverRepository, TruckRepository
from app.main import create_app
from tests.api.test_validation import valid_payload


def _client_with_tiny_fleet(tmp_path) -> TestClient:
    """Create an API client with only three valid fleet pairs."""

    settings = Settings(db_path=str(tmp_path / "http-race.db"), data_dir="data")
    client = TestClient(create_app(settings))
    client.__enter__()
    drivers = [Driver(f"D{i}", f"Driver {i}", LicenceClass.LMV, False, Depot.DEL,
                      0, True, 4.0) for i in range(3)]
    trucks = [Truck(f"T{i}", "van", 1000, 20, 5000, False, False,
                    Depot.DEL, TruckStatus.AVAILABLE) for i in range(3)]
    connection = connect(settings)
    try:
        connection.execute("DELETE FROM drivers")
        connection.execute("DELETE FROM trucks")
        DriverRepository(connection).insert_many(drivers)
        TruckRepository(connection).insert_many(trucks)
    finally:
        connection.close()
    return client


def test_http_scarce_resource_and_retry_races(tmp_path) -> None:
    """Shared TestClient handles concurrent reservations and same-ID retries."""

    client = _client_with_tiny_fleet(tmp_path)
    try:
        barrier = Barrier(16)

        def scarce(index: int) -> int:
            if index < 16:
                barrier.wait(timeout=10)
            response = client.post("/orders/route", json=valid_payload(f"HTTP-RACE-{index}"))
            return response.status_code

        with ThreadPoolExecutor(max_workers=16) as pool:
            statuses = list(pool.map(scarce, range(20)))
        assert statuses.count(201) == 3
        assert statuses.count(409) == 17

        retry_client = _client_with_tiny_fleet(tmp_path / "retry")
        try:
            retry_barrier = Barrier(10)

            def retry(_: int) -> tuple[int, dict]:
                retry_barrier.wait(timeout=10)
                response = retry_client.post(
                    "/orders/route", json=valid_payload("HTTP-RETRY-SAME")
                )
                return response.status_code, response.json()

            with ThreadPoolExecutor(max_workers=10) as pool:
                results = list(pool.map(retry, range(10)))
            assert [status for status, _ in results].count(201) == 1
            assert [status for status, _ in results].count(200) == 9
            assert len({(body["driver"]["driver_id"], body["truck"]["truck_id"])
                        for _, body in results}) == 1
        finally:
            retry_client.__exit__(None, None, None)
    finally:
        client.__exit__(None, None, None)


def test_http_busy_database_returns_503_then_recovers(tmp_path) -> None:
    """A database writer lock maps to 503 and the request succeeds after release."""

    from app.config import Settings

    settings = Settings(db_path=str(tmp_path / "busy.db"), data_dir="data",
                        db_busy_timeout_ms=100)
    with TestClient(create_app(settings)) as client:
        locker = connect(settings)
        try:
            locker.execute("BEGIN IMMEDIATE")
            busy = client.post("/orders/route", json=valid_payload("HTTP-BUSY"))
            assert busy.status_code == 503
            assert busy.json()["error"]["code"] == "DATABASE_BUSY"
            assert busy.headers["Retry-After"] == "1"
        finally:
            locker.execute("ROLLBACK")
            locker.close()
        assert client.post("/orders/route", json=valid_payload("HTTP-BUSY")).status_code == 201
