"""Batch priority ordering and transaction tests."""

import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from app.domain.models import (
    Depot, Driver, LicenceClass, Priority, Truck, TruckStatus,
)
from app.infra.db import connect
from app.infra.repositories import AssignmentRepository
from tests.helpers import build_service, make_order


def test_express_order_is_processed_before_earlier_standard(tmp_path: Path) -> None:
    """Express gets the only available pair even when it appears last."""

    driver = Driver("D1", "Driver", LicenceClass.LMV, False, Depot.DEL, 0, True, 4.5)
    truck = Truck("T1", "van", 100, 10, 5000, False, False, Depot.DEL,
                  TruckStatus.AVAILABLE)
    service, _ = build_service(tmp_path, [driver], [truck])
    standard = make_order("STANDARD")
    express = replace(standard, order_id="EXPRESS", priority=Priority.EXPRESS)
    result = service.route_batch([(0, standard), (1, express)])
    assert result.processing_order == [1, 0]
    assert result.outcomes[1].kind == "created"
    assert result.outcomes[0].kind == "unroutable"


def test_batch_failure_rolls_back_all_inserted_rows(tmp_path: Path,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    """An unexpected insert failure rolls back every earlier batch assignment."""

    service, settings = build_service(tmp_path)
    original = AssignmentRepository.insert
    def insert_then_fail(self, *args, **kwargs):
        original(self, *args, **kwargs)
        raise sqlite3.OperationalError("forced failure after insert")

    monkeypatch.setattr(AssignmentRepository, "insert", insert_then_fail)
    with pytest.raises(sqlite3.OperationalError):
        service.route_batch([(0, make_order("ONE")), (1, make_order("TWO"))])
    connection = connect(settings)
    try:
        assert connection.execute("SELECT COUNT(*) FROM assignments").fetchone()[0] == 0
    finally:
        connection.close()


def test_special_requirements_are_processed_before_easy_orders(tmp_path: Path) -> None:
    """Hazmat and temperature-controlled work gets the only specialist pair first."""

    from dataclasses import replace

    from app.domain.models import Location

    driver = Driver("D1", "Driver", LicenceClass.LMV, True, Depot.DEL, 0, True, 4.5)
    truck = Truck("T1", "special", 100, 10, 5000, True, True, Depot.DEL,
                  TruckStatus.AVAILABLE)
    service, _ = build_service(tmp_path, [driver], [truck])
    easy = make_order("EASY")
    hard = replace(easy, order_id="HARD", pickup=Location(28.6139, 77.2090),
                   temp_controlled=True, hazmat=True)
    result = service.route_batch([(0, easy), (1, hard)])
    assert result.processing_order == [1, 0]
    assert result.outcomes[1].kind == "created"
    assert result.outcomes[0].kind == "unroutable"
