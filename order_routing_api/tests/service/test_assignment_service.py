"""Assignment service lifecycle and driver-hour tests."""

from dataclasses import replace
from pathlib import Path

import pytest

from app.domain.errors import AssignmentNotFoundError, InvalidStateTransitionError
from app.domain.models import AssignmentStatus, Depot, Driver, LicenceClass, Location, Truck, TruckStatus
from app.infra.db import connect
from app.infra.repositories import DriverRepository
from app.services.assignment_service import AssignmentService
from tests.helpers import build_service, make_order


def test_cancel_frees_resources_and_order_id_can_be_reused(tmp_path: Path) -> None:
    """Cancel frees the active pair and a later route creates a newer row."""

    routing, settings = build_service(tmp_path)
    service = AssignmentService(settings)
    first = routing.route_order(make_order())
    cancelled = service.cancel("O1")
    assert cancelled.assignment.status == AssignmentStatus.CANCELLED
    assert routing.list_drivers(available=True)
    second = routing.route_order(make_order())
    assert second.kind == "created"
    assert second.assignment.id > first.assignment.id
    assert service.get_assignment("O1").assignment.id == second.assignment.id


def test_cancel_idempotency_transitions_and_missing(tmp_path: Path) -> None:
    """Repeated cancellation is stable and invalid transitions are rejected."""

    routing, settings = build_service(tmp_path)
    service = AssignmentService(settings)
    routing.route_order(make_order())
    first = service.cancel("O1").assignment
    second = service.cancel("O1").assignment
    assert first.updated_at == second.updated_at
    with pytest.raises(InvalidStateTransitionError):
        service.complete("O1")
    with pytest.raises(AssignmentNotFoundError):
        service.cancel("unknown")
    with pytest.raises(AssignmentNotFoundError):
        service.get_assignment("unknown")


def test_complete_hours_once_and_lifecycle_errors(tmp_path: Path) -> None:
    """Completing records hours once, frees resources, and rejects later cancel."""

    routing, settings = build_service(tmp_path)
    service = AssignmentService(settings)
    created = routing.route_order(make_order()).assignment
    before = routing.list_drivers()[0].item.hours_driven_today
    completed = service.complete("O1").assignment
    assert completed.status == AssignmentStatus.COMPLETED
    after_first = routing.list_drivers()[0].item.hours_driven_today
    assert after_first == before + created.est_hours
    service.complete("O1")
    assert routing.list_drivers()[0].item.hours_driven_today == after_first
    with pytest.raises(InvalidStateTransitionError):
        service.cancel("O1")


def test_completed_hours_can_block_later_route(tmp_path: Path) -> None:
    """Hours added at completion are used by subsequent A7 evaluation."""

    driver = Driver("D1", "Driver", LicenceClass.LMV, False, Depot.DEL, 8.1, True, 4.5)
    truck = Truck("T1", "van", 100, 10, 5000, False, False, Depot.DEL,
                  TruckStatus.AVAILABLE)
    routing, settings = build_service(tmp_path, [driver], [truck])
    service = AssignmentService(settings)
    order = make_order("FINISH", pickup=Location(28.6139, 77.2090))
    created = routing.route_order(order)
    assert created.kind == "created"
    service.complete("FINISH")
    blocked = routing.route_order(make_order("AFTER", pickup=Location(28.6139, 77.2090)))
    assert blocked.kind == "unroutable"
    assert any(item.rule.name == "DRIVING_HOURS_EXCEEDED"
               for item in blocked.decision.blocked.rules)


def test_assignment_lists_newest_first_and_filter(tmp_path: Path) -> None:
    """History reads include all statuses and apply exact status filters."""

    routing, settings = build_service(tmp_path)
    service = AssignmentService(settings)
    routing.route_order(make_order("ONE"))
    service.cancel("ONE")
    routing.route_order(make_order("TWO"))
    all_items = service.list_assignments()
    assert [item.assignment.order_id for item in all_items] == ["TWO", "ONE"]
    assert [item.assignment.order_id for item in
            service.list_assignments(AssignmentStatus.CANCELLED)] == ["ONE"]
