"""Golden routing outcomes for deliberately problematic sample orders."""

from pathlib import Path

from app.domain.engine import evaluate
from app.domain.models import Depot
from app.infra.csv_loader import load_drivers, load_orders, load_trucks

DATA = Path(__file__).resolve().parents[2] / "data"


def test_sample_order_golden_outcomes() -> None:
    """Data examples are evaluated by routing rules without changing the CSVs."""

    drivers = load_drivers(DATA / "drivers.csv").records
    trucks = load_trucks(DATA / "trucks.csv").records
    orders = {order.order_id: order for order in load_orders(DATA / "orders.csv").records}
    expectations = {
        "O0026": "WEIGHT_CAPACITY", "O0020": "VOLUME_CAPACITY",
        "O0027": "DRIVER_NOT_HAZMAT_CERTIFIED", "O0029": "DRIVING_HOURS_EXCEEDED",
    }
    for order_id, rule_name in expectations.items():
        report = evaluate(orders[order_id], trucks, drivers).blocked
        assert report is not None
        assert rule_name in {item.rule.name for item in report.rules}
    chosen = evaluate(orders["O0012"], trucks, drivers).chosen
    assert chosen is not None
    assert (chosen.truck.truck_id, chosen.driver.driver_id, chosen.depot) == (
        "T017", "D015", Depot.BLR
    )
