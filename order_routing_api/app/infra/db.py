"""SQLite connection, schema, and transaction helpers."""

import sqlite3
from contextlib import contextmanager
from typing import Iterator

from app.config import Settings, resolve_path
from app.domain.errors import DatabaseBusyError


def connect(settings: Settings) -> sqlite3.Connection:
    """Open a configured SQLite connection with WAL and foreign keys enabled."""

    db_path = resolve_path(settings.db_path)
    connection = sqlite3.connect(
        db_path, timeout=settings.db_busy_timeout_ms / 1000,
        isolation_level=None, check_same_thread=False,
    )
    connection.row_factory = sqlite3.Row
    connection.execute(f"PRAGMA busy_timeout = {int(settings.db_busy_timeout_ms)}")
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _translate_busy(exc: sqlite3.OperationalError) -> DatabaseBusyError | None:
    """Translate SQLite lock errors while leaving unrelated errors intact."""

    if "locked" in str(exc).casefold() or "busy" in str(exc).casefold():
        return DatabaseBusyError("database is busy; retry the request")
    return None


@contextmanager
def transaction(connection: sqlite3.Connection, immediate: bool = True) -> Iterator[None]:
    """Run an explicit transaction and roll back on every exception."""

    try:
        connection.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
        yield
        connection.execute("COMMIT")
    except sqlite3.OperationalError as exc:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        translated = _translate_busy(exc)
        if translated is not None:
            raise translated from exc
        raise
    except BaseException:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise


def init_schema(connection: sqlite3.Connection) -> None:
    """Create all fleet and assignment tables and indexes idempotently."""

    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS drivers (
            driver_id TEXT PRIMARY KEY,
            name TEXT NOT NULL CHECK(length(name) > 0),
            licence_class TEXT NOT NULL CHECK(licence_class IN ('LMV','HMV')),
            hazmat_certified INTEGER NOT NULL CHECK(hazmat_certified IN (0,1)),
            depot TEXT NOT NULL CHECK(depot IN ('DEL','BOM','BLR','HYD')),
            hours_driven_today REAL NOT NULL CHECK(hours_driven_today BETWEEN 0 AND 24),
            on_duty INTEGER NOT NULL CHECK(on_duty IN (0,1)),
            rating REAL NOT NULL CHECK(rating BETWEEN 1 AND 5)
        );
        CREATE TABLE IF NOT EXISTS trucks (
            truck_id TEXT PRIMARY KEY,
            type TEXT NOT NULL CHECK(length(type) > 0),
            capacity_kg REAL NOT NULL CHECK(capacity_kg > 0),
            capacity_m3 REAL NOT NULL CHECK(capacity_m3 > 0),
            gvw_kg REAL NOT NULL CHECK(gvw_kg > 0),
            refrigerated INTEGER NOT NULL CHECK(refrigerated IN (0,1)),
            hazmat_approved INTEGER NOT NULL CHECK(hazmat_approved IN (0,1)),
            depot TEXT NOT NULL CHECK(depot IN ('DEL','BOM','BLR','HYD')),
            status TEXT NOT NULL CHECK(status IN ('available','maintenance'))
        );
        CREATE TABLE IF NOT EXISTS assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('active','completed','cancelled')),
            driver_id TEXT NOT NULL REFERENCES drivers(driver_id),
            truck_id TEXT NOT NULL REFERENCES trucks(truck_id),
            depot TEXT NOT NULL,
            order_payload TEXT NOT NULL,
            payload_hash TEXT NOT NULL,
            dist_depot_pickup_km REAL NOT NULL,
            dist_pickup_drop_km REAL NOT NULL,
            est_hours REAL NOT NULL CHECK(est_hours >= 0),
            reason TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS uq_assignments_order_blocking
            ON assignments(order_id) WHERE status IN ('active','completed');
        CREATE UNIQUE INDEX IF NOT EXISTS uq_assignments_driver_active
            ON assignments(driver_id) WHERE status = 'active';
        CREATE UNIQUE INDEX IF NOT EXISTS uq_assignments_truck_active
            ON assignments(truck_id) WHERE status = 'active';
        CREATE INDEX IF NOT EXISTS ix_assignments_created ON assignments(id DESC);
        """
    )
