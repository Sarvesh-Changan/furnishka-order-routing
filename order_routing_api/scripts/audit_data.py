"""Inspect sample CSV quality and summarize the usable fleet."""

import argparse
import sys
from collections import Counter
from pathlib import Path

# Running this file directly sets sys.path[0] to scripts/, so add the project root.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.domain.models import Depot, Priority, TruckStatus  # noqa: E402
from app.infra.csv_loader import (  # noqa: E402
    DataFileError, LoadResult, load_drivers, load_orders, load_trucks,
)


def _show_result(filename: str, result: LoadResult[object]) -> None:
    """Print row counts followed by each issue in stable source order."""

    print(f"{filename}: read {result.rows_read}, loaded {len(result.records)}, "
          f"quarantined {result.quarantined_rows}")
    for issue in result.issues:
        field = f" {issue.field}" if issue.field else ""
        record_id = f" {issue.record_id}" if issue.record_id else ""
        print(f"  line {issue.line} [{issue.severity}] {issue.code}{record_id}{field}: "
              f"{issue.message}")


def main(argv: list[str] | None = None) -> int:
    """Audit the three data files under the selected directory."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", default=str(PROJECT_ROOT / "data"))
    args = parser.parse_args(argv)
    data_dir = Path(args.data_dir)
    if not data_dir.is_absolute():
        data_dir = PROJECT_ROOT / data_dir
    try:
        drivers = load_drivers(data_dir / "drivers.csv")
        trucks = load_trucks(data_dir / "trucks.csv")
        orders = load_orders(data_dir / "orders.csv")
    except DataFileError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    _show_result("drivers.csv", drivers)
    _show_result("trucks.csv", trucks)
    _show_result("orders.csv", orders)
    print("Fleet summary:")
    for depot in Depot:
        depot_drivers = [item for item in drivers.records if item.depot == depot]
        depot_trucks = [item for item in trucks.records if item.depot == depot]
        on_duty = sum(item.on_duty for item in depot_drivers)
        available = sum(item.status == TruckStatus.AVAILABLE for item in depot_trucks)
        print(f"  {depot.value}: drivers {len(depot_drivers)}/{on_duty} on duty, "
              f"trucks {len(depot_trucks)}/{available} available")
    print(f"  trucks in maintenance: "
          f"{sum(item.status == TruckStatus.MAINTENANCE for item in trucks.records)}")
    print(f"  drivers off duty: {sum(not item.on_duty for item in drivers.records)}")
    priorities = Counter(item.priority for item in orders.records)
    print("Orders summary:")
    for priority in Priority:
        print(f"  {priority.value}: {priorities[priority]}")
    print(f"  temp_controlled: {sum(item.temp_controlled for item in orders.records)}")
    print(f"  hazmat: {sum(item.hazmat for item in orders.records)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
