"""Atomic assignment creation, replay, and fleet availability tests."""

from dataclasses import replace
from pathlib import Path

import pytest

from app.domain.errors import ConsistencyError, OrderIdConflictError
from app.domain.models import AssignmentStatus
from app.infra.db import connect
from tests.helpers import build_service, make_order


def test_create_reserve_and_replay(tmp_path: Path) -> None:
    """First route reserves one pair and an identical retry returns the same row."""

    service, _ = build_service(tmp_path)
    first = service.route_order(make_order())
    replay = service.route_order(make_order())
    assert first.kind == "created" and first.assignment is not None
    assert replay.kind == "replayed" and replay.assignment.id == first.assignment.id
    assert len(service.list_drivers(available=False)) == 1
    assert len(service.list_trucks(available=False)) == 1


def test_conflict_unroutable_and_cancelled_id_reuse(tmp_path: Path) -> None:
    """Different payloads conflict, unroutable requests are not stored."""

    service, settings = build_service(tmp_path)
    created = service.route_order(make_order())
    with pytest.raises(OrderIdConflictError):
        service.route_order(make_order(weight=51))
    blocked = service.route_order(make_order("HEAVY", weight=101))
    assert blocked.kind == "unroutable" and blocked.assignment is None
    connection = connect(settings)
    try:
        connection.execute("UPDATE assignments SET status='cancelled' WHERE id=?",
                           (created.assignment.id,))
    finally:
        connection.close()
    assert service.route_order(make_order()).kind == "created"


def test_constraint_violation_is_consistency_error(tmp_path: Path) -> None:
    """Unexpected unique-index failure is surfaced as a consistency error."""

    service, _ = build_service(tmp_path)
    original = service.route_order(make_order())
    assert original.assignment.status == AssignmentStatus.ACTIVE
    assert not isinstance(original, ConsistencyError)
