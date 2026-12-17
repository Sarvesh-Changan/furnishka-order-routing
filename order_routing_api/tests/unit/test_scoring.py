"""Candidate score ordering and explanation tests."""

from dataclasses import replace

from app.domain.models import (
    Depot, Driver, LicenceClass, Location, Order, Priority, Truck, TruckStatus,
)
from app.domain.scoring import candidate_score, explain
from app.domain.engine import Candidate


def setup_pair() -> tuple[Driver, Truck, Order]:
    """Build a simple ordinary delivery candidate."""

    return (
        Driver("D1", "Driver", LicenceClass.LMV, False, Depot.DEL, 0, True, 4),
        Truck("T1", "van", 100, 10, 5000, False, False, Depot.DEL, TruckStatus.AVAILABLE),
        Order("O1", None, Location(28.6139, 77.2090), Location(28.6139, 77.2090),
              50, 5, False, False, Priority.STANDARD),
    )


def test_score_prefers_non_specialized_truck_and_tighter_fit() -> None:
    """Unused scarce capabilities rank before capacity fit."""

    driver, truck, order = setup_pair()
    specialized = replace(truck, truck_id="T0", refrigerated=True)
    assert candidate_score(truck, driver, order, 0.5) < candidate_score(
        specialized, driver, order, 0.5
    )
    tighter = replace(truck, capacity_kg=60, capacity_m3=6)
    assert candidate_score(tighter, driver, order, 0.5) < candidate_score(
        truck, driver, order, 0.5
    )


def test_priority_driver_scores_and_explanation() -> None:
    """Express favors rating, standard favors fewer remaining hours."""

    driver, truck, order = setup_pair()
    lower_rating = replace(driver, driver_id="D2", rating=3.5, hours_driven_today=5)
    higher_rating = replace(driver, driver_id="D3", rating=4.8, hours_driven_today=0)
    express = replace(order, priority=Priority.EXPRESS)
    assert candidate_score(truck, higher_rating, express, 0.5) < candidate_score(
        truck, lower_rating, express, 0.5
    )
    assert candidate_score(truck, lower_rating, order, 0.5) < candidate_score(
        truck, higher_rating, order, 0.5
    )
    candidate = Candidate(driver, truck, Depot.DEL, 0, 0, 0, 0.5,
                          candidate_score(truck, driver, order, 0.5), (), 0.5, 0.5,
                          0.5, 8.5)
    summary, details = explain(candidate, order, 1)
    assert len(summary.split(".")) >= 3
    assert {"valid_pair_count", "rules_passed", "waste_points", "wasted_capabilities",
            "truck_fit", "driver_selection", "selection_tiers"} <= details.keys()


def test_waste_and_id_tiers_are_deterministic() -> None:
    """Hazmat capability and stable IDs participate in the documented tiers."""

    driver, truck, order = setup_pair()
    certified = replace(driver, driver_id="D0", hazmat_certified=True)
    assert candidate_score(truck, driver, order, 0.5) < candidate_score(
        truck, certified, order, 0.5
    )
    lower_id_truck = replace(truck, truck_id="T0")
    assert candidate_score(lower_id_truck, driver, order, 0.5) < candidate_score(
        truck, driver, order, 0.5
    )
