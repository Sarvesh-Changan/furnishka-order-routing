"""Pure fleet evaluation tests."""

from dataclasses import replace

from app.domain.engine import evaluate
from app.domain.models import (
    Depot, Driver, LicenceClass, Location, Order, Priority, Truck, TruckStatus,
)
from app.domain.rules import RuleCode


def fleet() -> tuple[Driver, Truck, Order]:
    """Create one valid fleet pair and a nearby request."""

    return (
        Driver("D1", "Driver", LicenceClass.LMV, False, Depot.DEL, 0, True, 4.5),
        Truck("T1", "van", 100, 10, 5000, False, False, Depot.DEL, TruckStatus.AVAILABLE),
        Order("O1", None, Location(28.6139, 77.2090), Location(28.7, 77.3),
              50, 5, False, False, Priority.STANDARD),
    )


def test_valid_pair_busy_and_input_order_are_deterministic() -> None:
    """Engine chooses a valid pair and respects busy IDs without mutation."""

    driver, truck, order = fleet()
    second_driver = replace(driver, driver_id="D2", rating=4)
    second_truck = replace(truck, truck_id="T2")
    trucks = [second_truck, truck]
    drivers = [second_driver, driver]
    decision = evaluate(order, trucks, drivers)
    assert decision.chosen is not None
    assert decision.chosen.truck.truck_id == "T1"
    assert decision.chosen.driver.driver_id == "D1"
    shuffled = evaluate(
        order, list(reversed(trucks)), list(reversed(drivers))
    )
    assert shuffled.chosen == decision.chosen
    assert evaluate(order, trucks, drivers, busy_truck_ids={"T1", "T2"}).chosen is None
    assert trucks == [second_truck, truck]
    assert drivers == [second_driver, driver]


def test_blocked_report_has_counts_and_rule_breakdowns() -> None:
    """Blocked requests report rejected rules and nearby depot data."""

    driver, truck, order = fleet()
    decision = evaluate(replace(order, weight_kg=101), [truck], [driver])
    assert decision.blocked is not None
    assert decision.blocked.eligible_trucks == 0
    assert decision.blocked.nearest_depot == Depot.DEL
    assert RuleCode.WEIGHT_CAPACITY in {item.rule for item in decision.blocked.rules}
    assert all(item.rejected_count > 0 for item in decision.blocked.rules)
