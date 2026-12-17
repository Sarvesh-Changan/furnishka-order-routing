"""Deterministic lexicographic candidate scoring and explanations."""

from typing import Any

from app.domain.models import Driver, LicenceClass, Order, Truck
from app.domain.rules import MAX_DRIVING_HOURS


def wasted_capabilities(truck: Truck, driver: Driver, order: Order) -> list[str]:
    """List special capabilities that this order does not use."""

    wasted: list[str] = []
    if truck.refrigerated and not order.temp_controlled:
        wasted.append("refrigeration")
    if truck.hazmat_approved and not order.hazmat:
        wasted.append("truck hazmat approval")
    if driver.hazmat_certified and not order.hazmat:
        wasted.append("driver hazmat certification")
    if driver.licence_class == LicenceClass.HMV and truck.gvw_kg <= 7500:
        wasted.append("HMV licence")
    return wasted


def candidate_score(
    truck: Truck, driver: Driver, order: Order, trip_hours: float
) -> tuple[Any, ...]:
    """Return the score tuple, where a lower value is preferred."""

    waste_points = len(wasted_capabilities(truck, driver, order))
    weight_ratio = order.weight_kg / truck.capacity_kg
    volume_ratio = order.volume_m3 / truck.capacity_m3
    tightness = 1 - max(weight_ratio, volume_ratio)
    headroom = MAX_DRIVING_HOURS - (driver.hours_driven_today + trip_hours)
    if order.priority.value == "express":
        driver_key = (-driver.rating, -headroom)
    else:
        driver_key = (headroom, 0)
    return (waste_points, round(tightness, 6), *driver_key, truck.truck_id, driver.driver_id)


def explain(candidate: Any, order: Order, valid_pair_count: int) -> tuple[str, dict[str, Any]]:
    """Explain the selected candidate's fit and place in each scoring tier."""

    truck: Truck = candidate.truck
    driver: Driver = candidate.driver
    waste = wasted_capabilities(truck, driver, order)
    weight_ratio = order.weight_kg / truck.capacity_kg
    volume_ratio = order.volume_m3 / truck.capacity_m3
    if order.priority.value == "express":
        driver_selection = f"highest rating available for express order ({driver.rating:.2f})"
    else:
        driver_selection = "least remaining driving headroom for a standard order"
    details = {
        "valid_pair_count": valid_pair_count,
        "rules_passed": [f"A{i}" for i in range(1, 9)],
        "waste_points": len(waste),
        "wasted_capabilities": waste,
        "truck_fit": {
            "weight_ratio": round(weight_ratio, 6),
            "volume_ratio": round(volume_ratio, 6),
            "binding_ratio": round(max(weight_ratio, volume_ratio), 6),
        },
        "driver_selection": driver_selection,
        "selection_tiers": [
            "fewest unused special capabilities",
            "tightest capacity fit",
            "priority-specific driver selection",
            "truck_id then driver_id",
        ],
    }
    summary = (f"Selected truck {truck.truck_id} and driver {driver.driver_id} from "
               f"{valid_pair_count} valid pair(s). The pair wastes {len(waste)} special "
               f"capability point(s) and has a binding capacity ratio of "
               f"{max(weight_ratio, volume_ratio):.2f}. The driver was selected by the "
               f"{order.priority.value} priority rule.")
    return summary, details
