"""CSV fleet seeding and restart-preservation tests."""

from pathlib import Path

from app.config import Settings
from app.infra.db import connect, init_schema
from app.infra.repositories import DriverRepository, TruckRepository
from app.infra.seed import initialize_database, seed_if_empty


def test_seed_counts_and_preserves_state(tmp_path: Path) -> None:
    """Seed inserts 30/32 rows once and never overwrites later modifications."""

    settings = Settings(db_path=str(tmp_path / "routing.db"), data_dir="data")
    initialize_database(settings)
    connection = connect(settings)
    try:
        assert len(DriverRepository(connection).list_all()) == 30
        assert len(TruckRepository(connection).list_all()) == 32
        connection.execute("UPDATE drivers SET rating=2.1 WHERE driver_id='D001'")
        seed_if_empty(connection, Path(__file__).resolve().parents[2] / "data")
        assert DriverRepository(connection).get("D001").rating == 2.1
    finally:
        connection.close()


def test_seed_empty_table_only(tmp_path: Path) -> None:
    """A populated drivers table does not prevent an empty truck table being seeded."""

    settings = Settings(db_path=str(tmp_path / "partial.db"), data_dir="data")
    connection = connect(settings)
    try:
        init_schema(connection)
        connection.execute("INSERT INTO drivers VALUES ('D','Name','LMV',0,'DEL',0,1,4)")
        seed_if_empty(connection, Path(__file__).resolve().parents[2] / "data")
        assert len(DriverRepository(connection).list_all()) == 1
        assert len(TruckRepository(connection).list_all()) == 32
    finally:
        connection.close()
