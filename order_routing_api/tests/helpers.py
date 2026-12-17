"""Reusable small database and fleet fixtures for service tests."""

from pathlib import Path

from app.config import Settings
from app.domain.models import (
    Depot, Driver, LicenceClass, Location, Order, Priority, Truck, TruckStatus,
)
from app.infra.db import connect, init_schema
from app.infra.repositories import DriverRepository, TruckRepository
from app.services.routing_service import RoutingService


def build_service(tmp_path: Path, drivers: list[Driver] | None = None,
                  trucks: list[Truck] | None = None, timeout_ms: int = 5000
                  ) -> tuple[RoutingService, Settings]:
    """Create an initialized temporary database with a caller-supplied fleet."""

    settings = Settings(db_path=str(tmp_path / "fleet.db"), data_dir="data",
                        db_busy_timeout_ms=timeout_ms)
    Path(settings.db_path).parent.mkdir(parents=True, exist_ok=True)
    connection = connect(settings)
    try:
        init_schema(connection)
        DriverRepository(connection).insert_many(drivers or [
            Driver("D1", "Driver", LicenceClass.LMV, False, Depot.DEL, 0, True, 4.5)
        ])
        TruckRepository(connection).insert_many(trucks or [
            Truck("T1", "van", 100, 10, 5000, False, False, Depot.DEL,
                  TruckStatus.AVAILABLE)
        ])
    finally:
        connection.close()
    return RoutingService(settings), settings


def make_order(order_id: str = "O1", *, weight: float = 50,
               pickup: Location | None = None) -> Order:
    """Create a nearby standard order for a small fleet."""

    location = pickup or Location(28.6139, 77.2090)
    return Order(order_id, None, location, Location(28.7, 77.3), weight, 5,
                 False, False, Priority.STANDARD)
