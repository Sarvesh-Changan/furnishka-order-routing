"""Small SQL repositories over one caller-owned connection."""

import json
import sqlite3
from datetime import datetime, timezone

from app.domain.models import (
    Assignment, AssignmentStatus, Depot, Driver, LicenceClass, Order, Priority,
    Truck, TruckStatus,
)
from app.domain.serialization import order_from_dict, order_to_dict


def _bool(value: int) -> bool:
    """Convert a SQLite integer boolean to Python bool."""

    return bool(value)


class DriverRepository:
    """Read and update persisted drivers."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        """Bind the repository to an open SQLite connection."""

        self.connection = connection

    @staticmethod
    def _model(row: sqlite3.Row) -> Driver:
        """Convert a database row to a domain driver."""

        return Driver(row["driver_id"], row["name"], LicenceClass(row["licence_class"]),
                      _bool(row["hazmat_certified"]), Depot(row["depot"]),
                      row["hours_driven_today"], _bool(row["on_duty"]), row["rating"])

    def list_all(self) -> list[Driver]:
        """Return all drivers sorted by ID."""

        rows = self.connection.execute("SELECT * FROM drivers ORDER BY driver_id").fetchall()
        return [self._model(row) for row in rows]

    def get(self, driver_id: str) -> Driver | None:
        """Return one driver by ID."""

        row = self.connection.execute("SELECT * FROM drivers WHERE driver_id = ?",
                                      (driver_id,)).fetchone()
        return self._model(row) if row else None

    def insert_many(self, drivers: list[Driver]) -> None:
        """Insert drivers with parameterized values."""

        self.connection.executemany(
            "INSERT INTO drivers VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [(d.driver_id, d.name, d.licence_class.value, int(d.hazmat_certified), d.depot.value,
              d.hours_driven_today, int(d.on_duty), d.rating) for d in drivers],
        )

    def add_hours(self, driver_id: str, hours: float) -> None:
        """Add completed trip hours to one driver."""

        self.connection.execute(
            "UPDATE drivers SET hours_driven_today = hours_driven_today + ? WHERE driver_id = ?",
            (hours, driver_id),
        )


class TruckRepository:
    """Read and insert persisted trucks."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        """Bind the repository to an open SQLite connection."""

        self.connection = connection

    @staticmethod
    def _model(row: sqlite3.Row) -> Truck:
        """Convert a database row to a domain truck."""

        return Truck(row["truck_id"], row["type"], row["capacity_kg"], row["capacity_m3"],
                     row["gvw_kg"], _bool(row["refrigerated"]), _bool(row["hazmat_approved"]),
                     Depot(row["depot"]), TruckStatus(row["status"]))

    def list_all(self) -> list[Truck]:
        """Return all trucks sorted by ID."""

        rows = self.connection.execute("SELECT * FROM trucks ORDER BY truck_id").fetchall()
        return [self._model(row) for row in rows]

    def get(self, truck_id: str) -> Truck | None:
        """Return one truck by ID."""

        row = self.connection.execute("SELECT * FROM trucks WHERE truck_id = ?",
                                      (truck_id,)).fetchone()
        return self._model(row) if row else None

    def insert_many(self, trucks: list[Truck]) -> None:
        """Insert trucks with parameterized values."""

        self.connection.executemany(
            "INSERT INTO trucks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(t.truck_id, t.truck_type, t.capacity_kg, t.capacity_m3, t.gvw_kg,
              int(t.refrigerated), int(t.hazmat_approved), t.depot.value, t.status.value)
             for t in trucks],
        )


class AssignmentRepository:
    """Create, list, and transition persisted assignments."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        """Bind the repository to an open SQLite connection."""

        self.connection = connection

    @staticmethod
    def _model(row: sqlite3.Row) -> Assignment:
        """Convert a database row to a domain assignment."""

        return Assignment(
            id=row["id"], order_id=row["order_id"], status=AssignmentStatus(row["status"]),
            driver_id=row["driver_id"], truck_id=row["truck_id"], depot=Depot(row["depot"]),
            order=order_from_dict(json.loads(row["order_payload"])),
            payload_hash=row["payload_hash"],
            depot_to_pickup_km=row["dist_depot_pickup_km"],
            pickup_to_drop_km=row["dist_pickup_drop_km"], est_hours=row["est_hours"],
            reason=json.loads(row["reason"]), created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def insert(self, order: Order, payload_hash: str, driver_id: str, truck_id: str,
               depot: Depot, depot_to_pickup_km: float, pickup_to_drop_km: float,
               est_hours: float, reason: dict[str, object]) -> Assignment:
        """Insert and return a new active assignment."""

        now = datetime.now(timezone.utc).isoformat()
        cursor = self.connection.execute(
            """INSERT INTO assignments (
                order_id,status,driver_id,truck_id,depot,order_payload,payload_hash,
                dist_depot_pickup_km,dist_pickup_drop_km,est_hours,reason,created_at,updated_at
            ) VALUES (?, 'active', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (order.order_id, driver_id, truck_id, depot.value,
             json.dumps(order_to_dict(order), sort_keys=True, separators=(",", ":")), payload_hash,
             depot_to_pickup_km, pickup_to_drop_km, est_hours,
             json.dumps(reason, sort_keys=True, separators=(",", ":")), now, now),
        )
        row = self.connection.execute("SELECT * FROM assignments WHERE id = ?",
                                      (cursor.lastrowid,)).fetchone()
        return self._model(row)

    def get_blocking_by_order_id(self, order_id: str) -> Assignment | None:
        """Return the active or completed record that blocks reuse of an order ID."""

        row = self.connection.execute(
            "SELECT * FROM assignments WHERE order_id = ? AND status IN ('active','completed') "
            "ORDER BY id DESC LIMIT 1", (order_id,)
        ).fetchone()
        return self._model(row) if row else None

    def get_latest_by_order_id(self, order_id: str) -> Assignment | None:
        """Return the newest assignment record for an order ID."""

        row = self.connection.execute(
            "SELECT * FROM assignments WHERE order_id = ? ORDER BY id DESC LIMIT 1", (order_id,)
        ).fetchone()
        return self._model(row) if row else None

    def list(self, status: AssignmentStatus | None = None) -> list[Assignment]:
        """Return assignments newest first, optionally filtered by status."""

        if status is None:
            rows = self.connection.execute("SELECT * FROM assignments ORDER BY id DESC").fetchall()
        else:
            rows = self.connection.execute(
                "SELECT * FROM assignments WHERE status = ? ORDER BY id DESC", (status.value,)
            ).fetchall()
        return [self._model(row) for row in rows]

    def set_status(self, assignment_id: int, status: AssignmentStatus) -> Assignment:
        """Set assignment state and its update timestamp."""

        now = datetime.now(timezone.utc).isoformat()
        self.connection.execute("UPDATE assignments SET status = ?, updated_at = ? WHERE id = ?",
                                (status.value, now, assignment_id))
        row = self.connection.execute("SELECT * FROM assignments WHERE id = ?",
                                      (assignment_id,)).fetchone()
        return self._model(row)

    def busy_driver_ids(self) -> set[str]:
        """Return driver IDs with an active reservation."""

        rows = self.connection.execute(
            "SELECT driver_id FROM assignments WHERE status = 'active'").fetchall()
        return {row[0] for row in rows}

    def busy_truck_ids(self) -> set[str]:
        """Return truck IDs with an active reservation."""

        rows = self.connection.execute(
            "SELECT truck_id FROM assignments WHERE status = 'active'").fetchall()
        return {row[0] for row in rows}
