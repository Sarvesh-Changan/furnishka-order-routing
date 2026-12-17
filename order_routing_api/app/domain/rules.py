"""Pure hard-rule checks for delivery candidates."""

from enum import StrEnum
from typing import AbstractSet

from app.domain.geo import haversine_km
from app.domain.models import (
    DEPOT_LOCATIONS, Driver, LicenceClass, Location, Order, Truck, TruckStatus,
)

MAX_DRIVING_HOURS = 9.0
AVG_SPEED_KMH = 40.0
HANDLING_HOURS = 0.5
MAX_PICKUP_DISTANCE_KM = 100.0
HMV_GVW_THRESHOLD_KG = 7500.0
EPSILON = 1e-9


class RuleCode(StrEnum):
    """A named failure from hard rule family A1 through A8."""

    TRUCK_UNAVAILABLE = "TRUCK_UNAVAILABLE"
    DRIVER_OFF_DUTY = "DRIVER_OFF_DUTY"
    TRUCK_BUSY = "TRUCK_BUSY"
    DRIVER_BUSY = "DRIVER_BUSY"
    WEIGHT_CAPACITY = "WEIGHT_CAPACITY"
    VOLUME_CAPACITY = "VOLUME_CAPACITY"
    REFRIGERATION_REQUIRED = "REFRIGERATION_REQUIRED"
    TRUCK_NOT_HAZMAT_APPROVED = "TRUCK_NOT_HAZMAT_APPROVED"
    DRIVER_NOT_HAZMAT_CERTIFIED = "DRIVER_NOT_HAZMAT_CERTIFIED"
    HMV_LICENCE_REQUIRED = "HMV_LICENCE_REQUIRED"
    DEPOT_MISMATCH = "DEPOT_MISMATCH"
    DRIVING_HOURS_EXCEEDED = "DRIVING_HOURS_EXCEEDED"
    PICKUP_TOO_FAR = "PICKUP_TOO_FAR"

    @property
    def rule_id(self) -> str:
        """Return the corresponding rule family identifier."""

        return {
            RuleCode.TRUCK_UNAVAILABLE: "A1", RuleCode.DRIVER_OFF_DUTY: "A1",
            RuleCode.TRUCK_BUSY: "A1", RuleCode.DRIVER_BUSY: "A1",
            RuleCode.WEIGHT_CAPACITY: "A2", RuleCode.VOLUME_CAPACITY: "A2",
            RuleCode.REFRIGERATION_REQUIRED: "A3",
            RuleCode.TRUCK_NOT_HAZMAT_APPROVED: "A4",
            RuleCode.DRIVER_NOT_HAZMAT_CERTIFIED: "A4",
            RuleCode.HMV_LICENCE_REQUIRED: "A5", RuleCode.DEPOT_MISMATCH: "A6",
            RuleCode.DRIVING_HOURS_EXCEEDED: "A7", RuleCode.PICKUP_TOO_FAR: "A8",
        }[self]


def check_truck_a1(truck: Truck, busy_truck_ids: AbstractSet[str]) -> list[RuleCode]:
    """Check availability and active reservation for a truck."""

    failures: list[RuleCode] = []
    if truck.status != TruckStatus.AVAILABLE:
        failures.append(RuleCode.TRUCK_UNAVAILABLE)
    if truck.truck_id in busy_truck_ids:
        failures.append(RuleCode.TRUCK_BUSY)
    return failures


def check_driver_a1(driver: Driver, busy_driver_ids: AbstractSet[str]) -> list[RuleCode]:
    """Check duty status and active reservation for a driver."""

    failures: list[RuleCode] = []
    if not driver.on_duty:
        failures.append(RuleCode.DRIVER_OFF_DUTY)
    if driver.driver_id in busy_driver_ids:
        failures.append(RuleCode.DRIVER_BUSY)
    return failures


def check_a2(truck: Truck, order: Order) -> list[RuleCode]:
    """Check truck weight and volume capacities."""

    failures = []
    if order.weight_kg > truck.capacity_kg:
        failures.append(RuleCode.WEIGHT_CAPACITY)
    if order.volume_m3 > truck.capacity_m3:
        failures.append(RuleCode.VOLUME_CAPACITY)
    return failures


def check_a3(truck: Truck, order: Order) -> list[RuleCode]:
    """Check refrigeration requirements."""

    if order.temp_controlled and not truck.refrigerated:
        return [RuleCode.REFRIGERATION_REQUIRED]
    return []


def check_truck_a4(truck: Truck, order: Order) -> list[RuleCode]:
    """Check truck hazmat approval."""

    if order.hazmat and not truck.hazmat_approved:
        return [RuleCode.TRUCK_NOT_HAZMAT_APPROVED]
    return []


def check_driver_a4(driver: Driver, order: Order) -> list[RuleCode]:
    """Check driver hazmat certification."""

    if order.hazmat and not driver.hazmat_certified:
        return [RuleCode.DRIVER_NOT_HAZMAT_CERTIFIED]
    return []


def check_a8(depot_lat: float, depot_lon: float, order: Order) -> list[RuleCode]:
    """Check whether an entity's depot is close enough to the pickup."""

    distance = haversine_km(Location(depot_lat, depot_lon), order.pickup)
    return [RuleCode.PICKUP_TOO_FAR] if distance > MAX_PICKUP_DISTANCE_KM + EPSILON else []


def check_entity_a8(entity: Truck | Driver, order: Order) -> list[RuleCode]:
    """Check pickup proximity using the entity's assigned depot."""

    depot = DEPOT_LOCATIONS[entity.depot]
    return check_a8(depot.lat, depot.lon, order)


def trip_hours(truck: Truck, driver: Driver, order: Order) -> float:
    """Estimate driving and handling hours for a pair and delivery."""

    depot = DEPOT_LOCATIONS[truck.depot]
    distance = haversine_km(depot, order.pickup) + haversine_km(order.pickup, order.drop)
    return distance / AVG_SPEED_KMH + HANDLING_HOURS


def check_a5(truck: Truck, driver: Driver) -> list[RuleCode]:
    """Check whether vehicle gross weight requires an HMV licence."""

    return [RuleCode.HMV_LICENCE_REQUIRED] if (
        truck.gvw_kg > HMV_GVW_THRESHOLD_KG and driver.licence_class != LicenceClass.HMV
    ) else []


def check_a6(truck: Truck, driver: Driver) -> list[RuleCode]:
    """Check that the truck and driver are based at the same depot."""

    return [RuleCode.DEPOT_MISMATCH] if truck.depot != driver.depot else []


def check_a7(truck: Truck, driver: Driver, order: Order) -> list[RuleCode]:
    """Check the driver's remaining daily hours against the trip estimate."""

    if truck.depot != driver.depot:
        return []
    estimate = trip_hours(truck, driver, order)
    return [RuleCode.DRIVING_HOURS_EXCEEDED] if (
        driver.hours_driven_today + estimate > MAX_DRIVING_HOURS + EPSILON
    ) else []
