"""Hard rule boundary and failure tests."""

from dataclasses import replace

from app.domain.models import (
    Depot, Driver, LicenceClass, Location, Order, Priority, Truck, TruckStatus,
)
from app.domain.rules import (
    RuleCode, check_a2, check_a3, check_a5, check_a6, check_a7, check_driver_a1,
    check_driver_a4, check_entity_a8, check_truck_a1, check_truck_a4,
)


def fixtures() -> tuple[Driver, Truck, Order]:
    """Return a simple valid pair and zero-distance order."""

    driver = Driver("D1", "Driver", LicenceClass.LMV, False, Depot.DEL, 0, True, 4.0)
    truck = Truck("T1", "van", 100, 10, 5000, False, False, Depot.DEL,
                  TruckStatus.AVAILABLE)
    order = Order("O1", None, Location(28.6139, 77.2090), Location(28.6139, 77.2090),
                  50, 5, False, False, Priority.STANDARD)
    return driver, truck, order


def test_each_hard_rule_has_failing_and_passing_cases() -> None:
    """Every named rule can reject a candidate and allow a valid boundary case."""

    driver, truck, order = fixtures()
    assert not check_truck_a1(truck, set())
    assert RuleCode.TRUCK_BUSY in check_truck_a1(truck, {"T1"})
    assert RuleCode.TRUCK_UNAVAILABLE in check_truck_a1(
        replace(truck, status=TruckStatus.MAINTENANCE), set())
    assert not check_driver_a1(driver, set())
    assert RuleCode.DRIVER_BUSY in check_driver_a1(driver, {"D1"})
    assert RuleCode.DRIVER_OFF_DUTY in check_driver_a1(replace(driver, on_duty=False), set())
    assert not check_a2(truck, order)
    assert set(check_a2(truck, replace(order, weight_kg=101, volume_m3=11))) == {
        RuleCode.WEIGHT_CAPACITY, RuleCode.VOLUME_CAPACITY
    }
    assert not check_a3(truck, order)
    assert RuleCode.REFRIGERATION_REQUIRED in check_a3(
        truck, replace(order, temp_controlled=True))
    assert not check_truck_a4(truck, order)
    assert RuleCode.TRUCK_NOT_HAZMAT_APPROVED in check_truck_a4(
        truck, replace(order, hazmat=True))
    assert not check_driver_a4(driver, order)
    assert RuleCode.DRIVER_NOT_HAZMAT_CERTIFIED in check_driver_a4(
        driver, replace(order, hazmat=True))
    assert not check_a5(truck, driver)
    assert RuleCode.HMV_LICENCE_REQUIRED in check_a5(replace(truck, gvw_kg=7501), driver)
    assert not check_a5(replace(truck, gvw_kg=7500), driver)
    assert not check_a6(truck, driver)
    assert RuleCode.DEPOT_MISMATCH in check_a6(replace(truck, depot=Depot.BOM), driver)
    assert not check_a7(truck, replace(driver, hours_driven_today=8.5), order)
    assert RuleCode.DRIVING_HOURS_EXCEEDED in check_a7(
        truck, replace(driver, hours_driven_today=8.6), order)
    assert not check_entity_a8(truck, order)
    assert RuleCode.PICKUP_TOO_FAR in check_entity_a8(
        truck, replace(order, pickup=Location(29.6, 77.2090)))
