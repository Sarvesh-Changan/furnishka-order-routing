"""Initial fleet loading and database startup initialization."""

import logging

from app.config import Settings, resolve_path
from app.infra.csv_loader import load_drivers, load_trucks
from app.infra.db import connect, init_schema, transaction
from app.infra.repositories import DriverRepository, TruckRepository

logger = logging.getLogger(__name__)


def seed_if_empty(connection, data_dir) -> None:
    """Insert CSV fleet records into each empty fleet table only."""

    drivers_result = load_drivers(data_dir / "drivers.csv")
    trucks_result = load_trucks(data_dir / "trucks.csv")
    for result in (drivers_result, trucks_result):
        if result.quarantined_rows:
            logger.warning("Quarantined %d rows from %s during seeding",
                           result.quarantined_rows, result.issues[0].file)
    driver_repo = DriverRepository(connection)
    truck_repo = TruckRepository(connection)
    with transaction(connection):
        if connection.execute("SELECT COUNT(*) FROM drivers").fetchone()[0] == 0:
            driver_repo.insert_many(drivers_result.records)
        if connection.execute("SELECT COUNT(*) FROM trucks").fetchone()[0] == 0:
            truck_repo.insert_many(trucks_result.records)


def initialize_database(settings: Settings) -> None:
    """Create schema, seed an empty database, and always close the connection."""

    db_path = resolve_path(settings.db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = connect(settings)
    try:
        init_schema(connection)
        seed_if_empty(connection, resolve_path(settings.data_dir))
    finally:
        connection.close()
