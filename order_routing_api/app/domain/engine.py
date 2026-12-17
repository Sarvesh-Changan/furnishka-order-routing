"""Pure fleet evaluation and deterministic routing decision construction."""

from dataclasses import dataclass
from typing import AbstractSet, Sequence

from app.domain.geo import haversine_km
from app.domain.models import DEPOT_LOCATIONS, Depot, Driver, Order, Truck
from app.domain.rules import (
    RuleCode, check_a2, check_a3, check_a5, check_a6, check_a7, check_driver_a1,
    check_driver_a4, check_entity_a8, check_truck_a1, check_truck_a4, trip_hours,
)
from app.domain.scoring import candidate_score, explain, wasted_capabilities


@dataclass(frozen=True, slots=True)
class Candidate:
    """A valid driver-truck match and its calculated routing values."""

    driver: Driver
    truck: Truck
    depot: Depot
    depot_to_pickup_km: float
    pickup_to_drop_km: float
    total_distance_km: float
    estimated_hours: float
    score: tuple[object, ...]
    wasted_capabilities: tuple[str, ...]
    weight_ratio: float
    volume_ratio: float
    binding_ratio: float
    headroom_after: float


@dataclass(frozen=True, slots=True)
class RuleBreakdown:
    """Counts and examples for one rule that rejected candidates."""

    rule: RuleCode
    rule_id: str
    applies_to: str
    rejected_count: int
    evaluated_count: int
    sample_ids: tuple[str, ...]
    message: str


@dataclass(frozen=True, slots=True)
class BlockedReport:
    """Summary of why a request has no valid fleet pair."""

    summary: str
    total_trucks: int
    total_drivers: int
    eligible_trucks: int
    eligible_drivers: int
    eligible_pairs: int
    nearest_depot: Depot
    nearest_depot_km: float
    rules: tuple[RuleBreakdown, ...]


@dataclass(frozen=True, slots=True)
class RoutingDecision:
    """The chosen candidate or a report explaining why none is valid."""

    chosen: Candidate | None
    valid_pair_count: int
    reason_summary: str | None
    reason_details: dict[str, object] | None
    blocked: BlockedReport | None


def _blocked_report(order: Order, trucks: Sequence[Truck], drivers: Sequence[Driver],
                    truck_failures: dict[str, list[RuleCode]],
                    driver_failures: dict[str, list[RuleCode]],
                    pair_failures: list[tuple[Truck, Driver, list[RuleCode]]],
                    eligible_trucks: list[Truck], eligible_drivers: list[Driver]) -> BlockedReport:
    """Build aggregate rejection counts and human-readable examples."""

    counts: dict[tuple[RuleCode, str], list[str]] = {}
    evaluated: dict[tuple[RuleCode, str], int] = {}
    for truck in trucks:
        for rule in truck_failures[truck.truck_id]:
            key = (rule, "truck")
            counts.setdefault(key, []).append(truck.truck_id)
        for rule in (RuleCode.TRUCK_UNAVAILABLE, RuleCode.TRUCK_BUSY, RuleCode.WEIGHT_CAPACITY,
                     RuleCode.VOLUME_CAPACITY, RuleCode.REFRIGERATION_REQUIRED,
                     RuleCode.TRUCK_NOT_HAZMAT_APPROVED, RuleCode.PICKUP_TOO_FAR):
            evaluated[(rule, "truck")] = len(trucks)
    for driver in drivers:
        for rule in driver_failures[driver.driver_id]:
            key = (rule, "driver")
            counts.setdefault(key, []).append(driver.driver_id)
        for rule in (RuleCode.DRIVER_OFF_DUTY, RuleCode.DRIVER_BUSY,
                     RuleCode.DRIVER_NOT_HAZMAT_CERTIFIED, RuleCode.PICKUP_TOO_FAR):
            evaluated[(rule, "driver")] = len(drivers)
    pair_total = len(eligible_trucks) * len(eligible_drivers)
    for truck, driver, failures in pair_failures:
        for rule in failures:
            key = (rule, "pair")
            counts.setdefault(key, []).append(f"{truck.truck_id}/{driver.driver_id}")
    for rule in (RuleCode.HMV_LICENCE_REQUIRED, RuleCode.DEPOT_MISMATCH,
                 RuleCode.DRIVING_HOURS_EXCEEDED):
        evaluated[(rule, "pair")] = pair_total

    breakdowns: list[RuleBreakdown] = []
    for (rule, scope), ids in counts.items():
        examples = tuple(sorted(ids)[:3])
        message = _rule_message(rule, order, trucks, drivers, eligible_trucks,
                                 eligible_drivers, pair_failures)
        breakdowns.append(RuleBreakdown(rule, rule.rule_id, scope, len(ids),
                                        evaluated[(rule, scope)], examples, message))
    breakdowns.sort(key=lambda item: (item.rule_id, item.rule.value, item.applies_to))
    nearest = min(Depot, key=lambda depot: haversine_km(DEPOT_LOCATIONS[depot], order.pickup))
    nearest_km = haversine_km(DEPOT_LOCATIONS[nearest], order.pickup)
    dominant = max(breakdowns, key=lambda item: item.rejected_count, default=None)
    if dominant is None:
        summary = "No valid driver and truck pair; the fleet has no candidates."
    else:
        summary = f"No valid driver and truck pair; the dominant blocker is {dominant.rule.value}."
    return BlockedReport(summary, len(trucks), len(drivers), len(eligible_trucks),
                         len(eligible_drivers), pair_total, nearest, nearest_km,
                         tuple(breakdowns))


def _rule_message(rule: RuleCode, order: Order, trucks: Sequence[Truck],
                  drivers: Sequence[Driver], eligible_trucks: Sequence[Truck],
                  eligible_drivers: Sequence[Driver],
                  pair_failures: list[tuple[Truck, Driver, list[RuleCode]]]) -> str:
    """Create a concise quantitative explanation for a rule failure."""

    if rule == RuleCode.WEIGHT_CAPACITY:
        largest = max((truck.capacity_kg for truck in trucks), default=0.0)
        return f"Order weight {order.weight_kg:g} kg exceeds largest truck capacity {largest:g} kg."
    if rule == RuleCode.VOLUME_CAPACITY:
        largest = max((truck.capacity_m3 for truck in trucks), default=0.0)
        return (
            f"Order volume {order.volume_m3:g} m3 exceeds a candidate truck's capacity; "
            f"largest is {largest:g} m3."
        )
    if rule == RuleCode.PICKUP_TOO_FAR:
        distance = min((haversine_km(DEPOT_LOCATIONS[d], order.pickup) for d in Depot), default=0.0)
        return f"Nearest depot is {distance:.1f} km from pickup; the limit is 100 km."
    if rule == RuleCode.DRIVING_HOURS_EXCEEDED:
        return "Estimated trip hours exceed the driver's remaining 9-hour daily limit."
    if rule == RuleCode.HMV_LICENCE_REQUIRED:
        return "Truck GVW exceeds 7500 kg and the paired driver lacks an HMV licence."
    if rule == RuleCode.DEPOT_MISMATCH:
        return "The driver and truck are assigned to different depots."
    if rule == RuleCode.TRUCK_UNAVAILABLE:
        return "Truck status is not available."
    if rule == RuleCode.DRIVER_OFF_DUTY:
        return "Driver is not on duty."
    if rule == RuleCode.TRUCK_BUSY or rule == RuleCode.DRIVER_BUSY:
        return "Resource already has an active assignment."
    if rule == RuleCode.REFRIGERATION_REQUIRED:
        return "Order requires temperature control but the truck is not refrigerated."
    if rule == RuleCode.TRUCK_NOT_HAZMAT_APPROVED:
        return "Hazmat order requires an approved truck."
    if rule == RuleCode.DRIVER_NOT_HAZMAT_CERTIFIED:
        return "Hazmat order requires a certified driver."
    return "No candidate passed this hard rule."


def evaluate(order: Order, trucks: Sequence[Truck], drivers: Sequence[Driver], *,
             busy_truck_ids: AbstractSet[str] = frozenset(),
             busy_driver_ids: AbstractSet[str] = frozenset()) -> RoutingDecision:
    """Evaluate all candidates without mutating inputs or depending on input order."""

    truck_failures: dict[str, list[RuleCode]] = {}
    driver_failures: dict[str, list[RuleCode]] = {}
    eligible_trucks: list[Truck] = []
    eligible_drivers: list[Driver] = []
    for truck in trucks:
        failures = (check_truck_a1(truck, busy_truck_ids) + check_a2(truck, order) +
                    check_a3(truck, order) + check_truck_a4(truck, order) +
                    check_entity_a8(truck, order))
        truck_failures[truck.truck_id] = failures
        if not failures:
            eligible_trucks.append(truck)
    for driver in drivers:
        failures = (check_driver_a1(driver, busy_driver_ids) + check_driver_a4(driver, order) +
                    check_entity_a8(driver, order))
        driver_failures[driver.driver_id] = failures
        if not failures:
            eligible_drivers.append(driver)

    pair_failures: list[tuple[Truck, Driver, list[RuleCode]]] = []
    candidates: list[Candidate] = []
    for truck in eligible_trucks:
        for driver in eligible_drivers:
            failures = (
                check_a5(truck, driver)
                + check_a6(truck, driver)
                + check_a7(truck, driver, order)
            )
            pair_failures.append((truck, driver, failures))
            if failures:
                continue
            depot = DEPOT_LOCATIONS[truck.depot]
            d_pickup = haversine_km(depot, order.pickup)
            pickup_drop = haversine_km(order.pickup, order.drop)
            estimate = trip_hours(truck, driver, order)
            weight_ratio = order.weight_kg / truck.capacity_kg
            volume_ratio = order.volume_m3 / truck.capacity_m3
            headroom = 9.0 - (driver.hours_driven_today + estimate)
            candidates.append(Candidate(
                driver, truck, truck.depot, d_pickup, pickup_drop, d_pickup + pickup_drop,
                estimate, candidate_score(truck, driver, order, estimate),
                tuple(wasted_capabilities(truck, driver, order)), weight_ratio,
                volume_ratio, max(weight_ratio, volume_ratio), headroom,
            ))
    candidates.sort(key=lambda item: item.score)
    if candidates:
        chosen = candidates[0]
        summary, details = explain(chosen, order, len(candidates))
        return RoutingDecision(chosen, len(candidates), summary, details, None)
    blocked = _blocked_report(order, trucks, drivers, truck_failures, driver_failures,
                              pair_failures, eligible_trucks, eligible_drivers)
    return RoutingDecision(None, 0, None, None, blocked)
