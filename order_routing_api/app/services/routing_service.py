"""Atomic order routing and read-only fleet queries."""

import sqlite3
from dataclasses import dataclass

from app.config import Settings
from app.domain.engine import RoutingDecision, evaluate
from app.domain.errors import ConsistencyError, OrderIdConflictError
from app.domain.models import Assignment, AssignmentStatus, Driver, Order, Truck, TruckStatus
from app.domain.serialization import order_payload_hash
from app.infra.db import connect, transaction
from app.infra.repositories import AssignmentRepository, DriverRepository, TruckRepository


@dataclass(frozen=True, slots=True)
class RouteOutcome:
    """Result of a route request."""

    kind: str
    assignment: Assignment | None
    decision: RoutingDecision | None


@dataclass(frozen=True, slots=True)
class AssignmentView:
    """Assignment with the current driver and truck records."""

    assignment: Assignment
    driver: Driver
    truck: Truck


@dataclass(frozen=True, slots=True)
class FleetItem:
    """A fleet record paired with its current availability."""

    item: Driver | Truck
    available: bool


@dataclass(frozen=True, slots=True)
class BatchRouteResult:
    """Results for unique, valid batch entries and their processing order."""

    processing_order: list[int]
    outcomes: dict[int, RouteOutcome]


class RoutingService:
    """Perform routing and fleet reads using short-lived SQLite connections."""

    def __init__(self, settings: Settings) -> None:
        """Store immutable settings used for each operation."""

        self.settings = settings

    def route_order(self, order: Order) -> RouteOutcome:
        """Route an order atomically, replaying matching IDs idempotently."""

        connection = connect(self.settings)
        try:
            try:
                with transaction(connection):
                    return self._route_in_transaction(connection, order)
            except sqlite3.IntegrityError as exc:
                raise ConsistencyError(
                    "database uniqueness invariant rejected an assignment"
                ) from exc
        finally:
            connection.close()

    def route_batch(self, indexed_orders: list[tuple[int, Order]]) -> BatchRouteResult:
        """Route unique valid orders in priority order within one transaction."""

        ordered = sorted(indexed_orders, key=lambda entry: (
            0 if entry[1].priority.value == "express" else 1,
            -(int(entry[1].hazmat) + int(entry[1].temp_controlled)),
            -entry[1].weight_kg, entry[0],
        ))
        connection = connect(self.settings)
        try:
            try:
                with transaction(connection):
                    outcomes = {
                        index: self._route_in_transaction(connection, order)
                        for index, order in ordered
                    }
                    return BatchRouteResult([index for index, _ in ordered], outcomes)
            except sqlite3.IntegrityError as exc:
                raise ConsistencyError(
                    "database uniqueness invariant rejected a batch assignment"
                ) from exc
        finally:
            connection.close()

    @staticmethod
    def _route_in_transaction(connection, order: Order) -> RouteOutcome:
        """Shared single-order route logic; caller owns the surrounding transaction."""

        assignments = AssignmentRepository(connection)
        payload_hash = order_payload_hash(order)
        previous = assignments.get_blocking_by_order_id(order.order_id)
        if previous is not None:
            if previous.payload_hash != payload_hash:
                raise OrderIdConflictError(
                    f"order_id {order.order_id} was already used with a different payload"
                )
            return RouteOutcome("replayed", previous, None)
        drivers = DriverRepository(connection).list_all()
        trucks = TruckRepository(connection).list_all()
        decision = evaluate(
            order, trucks, drivers,
            busy_truck_ids=assignments.busy_truck_ids(),
            busy_driver_ids=assignments.busy_driver_ids(),
        )
        if decision.chosen is None:
            return RouteOutcome("unroutable", None, decision)
        chosen = decision.chosen
        reason = {"summary": decision.reason_summary, "details": decision.reason_details or {}}
        assignment = assignments.insert(
            order, payload_hash, chosen.driver.driver_id, chosen.truck.truck_id,
            chosen.depot, chosen.depot_to_pickup_km, chosen.pickup_to_drop_km,
            chosen.estimated_hours, reason,
        )
        return RouteOutcome("created", assignment, decision)

    def list_drivers(self, available: bool | None = None) -> list[FleetItem]:
        """List drivers and calculate active availability."""

        connection = connect(self.settings)
        try:
            repository = DriverRepository(connection)
            busy = AssignmentRepository(connection).busy_driver_ids()
            items = [FleetItem(driver, driver.on_duty and driver.driver_id not in busy)
                     for driver in repository.list_all()]
            return [item for item in items if available is None or item.available == available]
        finally:
            connection.close()

    def list_trucks(self, available: bool | None = None) -> list[FleetItem]:
        """List trucks and calculate active availability."""

        connection = connect(self.settings)
        try:
            repository = TruckRepository(connection)
            busy = AssignmentRepository(connection).busy_truck_ids()
            items = [FleetItem(truck, truck.status == TruckStatus.AVAILABLE and
                               truck.truck_id not in busy) for truck in repository.list_all()]
            return [item for item in items if available is None or item.available == available]
        finally:
            connection.close()

    def _assignment_view(self, connection, assignment: Assignment) -> AssignmentView:
        """Join one assignment to current driver and truck records."""

        driver = DriverRepository(connection).get(assignment.driver_id)
        truck = TruckRepository(connection).get(assignment.truck_id)
        if driver is None or truck is None:
            raise ConsistencyError("assignment references a missing fleet record")
        return AssignmentView(assignment, driver, truck)

    def assignment_view(self, assignment: Assignment) -> AssignmentView:
        """Return the current fleet records associated with an assignment."""

        connection = connect(self.settings)
        try:
            return self._assignment_view(connection, assignment)
        finally:
            connection.close()


def active_assignments(repository: AssignmentRepository) -> list[Assignment]:
    """Return active assignments; kept as a small typed helper for consumers."""

    return repository.list(AssignmentStatus.ACTIVE)
