"""Strict CSV readers that report row quality problems without routing judgments."""

import csv
import logging
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Generic, Literal, TypeVar

from app.domain.models import (
    Depot, Driver, LicenceClass, Location, Order, Priority, Truck, TruckStatus,
)

logger = logging.getLogger(__name__)


class DataFileError(Exception):
    """A fatal problem prevents reading a CSV file at all."""


@dataclass(frozen=True, slots=True)
class RowIssue:
    """One structured issue found while parsing a CSV file."""

    file: str
    line: int
    record_id: str | None
    severity: Literal["error", "warning"]
    code: str
    field: str | None
    message: str


T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class LoadResult(Generic[T]):
    """Parsed rows, quality issues, and source row counts."""

    records: list[T]
    issues: list[RowIssue]
    rows_read: int

    @property
    def errors(self) -> list[RowIssue]:
        """Return row issues that quarantine data."""

        return [issue for issue in self.issues if issue.severity == "error"]

    @property
    def warnings(self) -> list[RowIssue]:
        """Return non-fatal row issues."""

        return [issue for issue in self.issues if issue.severity == "warning"]

    @property
    def quarantined_rows(self) -> int:
        """Count distinct source lines with one or more errors."""

        return len({issue.line for issue in self.errors})


@dataclass(frozen=True, slots=True)
class _Spec:
    required: tuple[str, ...]
    factory: object


_DRIVER = _Spec(
    ("driver_id", "name", "licence_class", "hazmat_certified", "depot",
     "hours_driven_today", "on_duty", "rating"),
    Driver,
)
_TRUCK = _Spec(
    ("truck_id", "type", "capacity_kg", "capacity_m3", "gvw_kg", "refrigerated",
     "hazmat_approved", "depot", "status"),
    Truck,
)
_ORDER = _Spec(
    ("order_id", "customer", "pickup_lat", "pickup_lon", "drop_lat", "drop_lon",
     "weight_kg", "volume_m3", "temp_controlled", "hazmat", "priority"),
    Order,
)


def _enum(value: str, cls: type[Depot] | type[LicenceClass] | type[TruckStatus] | type[Priority],
          file: str, line: int, record_id: str | None, field: str,
          issues: list[RowIssue]) -> object | None:
    """Parse a case-insensitive enum value and record any error."""

    for item in cls:
        if item.value.casefold() == value.casefold():
            return item
    allowed = ", ".join(item.value for item in cls)
    issues.append(RowIssue(file, line, record_id, "error", "INVALID_CHOICE", field,
                           f"must be one of: {allowed}"))
    return None


def _parse_file(path: str | Path, kind: str) -> LoadResult[object]:
    """Read and validate one supported CSV format."""

    file_path = Path(path)
    filename = file_path.name
    spec = {"drivers": _DRIVER, "trucks": _TRUCK, "orders": _ORDER}[kind]
    issues: list[RowIssue] = []
    parsed: list[tuple[int, str | None, object | None, bool]] = []
    rows_read = 0
    try:
        with file_path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            headers = reader.fieldnames
            if not headers:
                raise DataFileError(f"{filename}: missing header")
            if len(set(headers)) != len(headers):
                raise DataFileError(f"{filename}: duplicate header names")
            missing = [name for name in spec.required if name not in headers]
            if missing:
                raise DataFileError(f"{filename}: missing required columns: {', '.join(missing)}")
            for extra in (name for name in headers if name not in spec.required):
                issues.append(RowIssue(filename, 1, None, "warning", "UNEXPECTED_COLUMN", extra,
                                       "column is ignored"))
            for raw in reader:
                line = reader.line_num
                overflow = raw.get(None)
                cells = {key: value.strip() for key, value in raw.items()
                         if key is not None and value is not None}
                if not cells and not overflow:
                    continue
                rows_read += 1
                id_field = {"drivers": "driver_id", "trucks": "truck_id",
                            "orders": "order_id"}[kind]
                record_id = cells.get(id_field) or None
                row_issues: list[RowIssue] = []
                if overflow:
                    row_issues.append(RowIssue(filename, line, record_id, "error", "MALFORMED_ROW",
                                               None, "row has more cells than the header"))
                values: dict[str, object] = {}

                def missing_value(field: str) -> bool:
                    if field not in cells or cells[field] == "":
                        row_issues.append(RowIssue(
                            filename, line, record_id, "error", "MISSING_VALUE", field,
                            "required value is missing"
                        ))
                        return True
                    return False

                def number(field: str, positive: bool = False,
                           bounds: tuple[float, float] | None = None) -> float | None:
                    if missing_value(field):
                        return None
                    try:
                        value = float(cells[field])
                    except (TypeError, ValueError):
                        value = math.nan
                    if not math.isfinite(value):
                        row_issues.append(RowIssue(
                            filename, line, record_id, "error", "INVALID_NUMBER", field,
                            "must be a finite number"
                        ))
                        return None
                    if positive and value <= 0:
                        row_issues.append(RowIssue(
                            filename, line, record_id, "error", "OUT_OF_RANGE", field,
                            "must be > 0"
                        ))
                    if bounds is not None and not bounds[0] <= value <= bounds[1]:
                        row_issues.append(RowIssue(
                            filename, line, record_id, "error", "OUT_OF_RANGE", field,
                            f"must be in [{bounds[0]}, {bounds[1]}]"
                        ))
                    return value

                def boolean(field: str) -> bool | None:
                    if missing_value(field):
                        return None
                    value = cells[field].casefold()
                    if value not in ("true", "false"):
                        row_issues.append(RowIssue(
                            filename, line, record_id, "error", "INVALID_BOOLEAN", field,
                            'must be "true" or "false"'
                        ))
                        return None
                    return value == "true"

                def choice(field: str, cls: type) -> object | None:
                    if missing_value(field):
                        return None
                    return _enum(cells[field], cls, filename, line, record_id, field, row_issues)

                def text_value(field: str, optional: bool = False) -> str | None:
                    if optional and cells.get(field, "") == "":
                        return None
                    if missing_value(field):
                        return None
                    return cells[field]

                try:
                    if kind == "drivers":
                        values = {
                            "driver_id": text_value("driver_id"), "name": text_value("name"),
                            "licence_class": choice("licence_class", LicenceClass),
                            "hazmat_certified": boolean("hazmat_certified"),
                            "depot": choice("depot", Depot),
                            "hours_driven_today": number("hours_driven_today", bounds=(0, 24)),
                            "on_duty": boolean("on_duty"),
                            "rating": number("rating", bounds=(1, 5)),
                        }
                        record = Driver(**values)
                    elif kind == "trucks":
                        values = {
                            "truck_id": text_value("truck_id"), "truck_type": text_value("type"),
                            "capacity_kg": number("capacity_kg", positive=True),
                            "capacity_m3": number("capacity_m3", positive=True),
                            "gvw_kg": number("gvw_kg", positive=True),
                            "refrigerated": boolean("refrigerated"),
                            "hazmat_approved": boolean("hazmat_approved"),
                            "depot": choice("depot", Depot),
                            "status": choice("status", TruckStatus),
                        }
                        record = Truck(**values)
                    else:
                        values = {
                            "order_id": text_value("order_id"),
                            "customer": text_value("customer", optional=True),
                            "pickup": Location(number("pickup_lat", bounds=(-90, 90)),
                                               number("pickup_lon", bounds=(-180, 180))),
                            "drop": Location(number("drop_lat", bounds=(-90, 90)),
                                             number("drop_lon", bounds=(-180, 180))),
                            "weight_kg": number("weight_kg", positive=True),
                            "volume_m3": number("volume_m3", positive=True),
                            "temp_controlled": boolean("temp_controlled"),
                            "hazmat": boolean("hazmat"),
                            "priority": choice("priority", Priority),
                        }
                        record = Order(**values)
                except (TypeError, ValueError):
                    record = None
                issues.extend(row_issues)
                parsed.append((line, record_id, record if not row_issues else None,
                               not row_issues))
    except DataFileError:
        raise
    except (OSError, UnicodeError, csv.Error) as exc:
        raise DataFileError(f"{filename}: cannot read CSV: {exc}") from exc

    by_id: dict[str, list[int]] = {}
    for index, (_, record_id, _, _) in enumerate(parsed):
        if record_id:
            by_id.setdefault(record_id, []).append(index)
    for record_id, indexes in by_id.items():
        if len(indexes) < 2:
            continue
        lines = [parsed[index][0] for index in indexes]
        all_valid = all(parsed[index][3] for index in indexes)
        same = all(parsed[indexes[0]][2] == parsed[index][2] for index in indexes[1:])
        if all_valid and same:
            for index in indexes[1:]:
                line = parsed[index][0]
                issues.append(RowIssue(filename, line, record_id, "warning",
                                       "DUPLICATE_ID_IDENTICAL", None,
                                       f"identical to line {lines[0]}; later copy ignored"))
                parsed[index] = (line, record_id, None, False)
        else:
            for index, line in zip(indexes, lines):
                others = [str(other) for other in lines if other != line]
                issues.append(RowIssue(filename, line, record_id, "error", "DUPLICATE_ID_CONFLICT",
                                       None, f"conflicts with line(s) {', '.join(others)}"))
                parsed[index] = (line, record_id, None, False)

    records = [record for _, _, record, valid in parsed if valid and record is not None]
    issues.sort(key=lambda issue: (issue.line, issue.field or ""))
    result = LoadResult(records, issues, rows_read)
    logger.info("Loaded %s: read=%d loaded=%d quarantined=%d", filename, rows_read,
                len(records), result.quarantined_rows)
    return result


def load_drivers(path: str | Path) -> LoadResult[Driver]:
    """Load drivers and report malformed rows."""

    return _parse_file(path, "drivers")  # type: ignore[return-value]


def load_trucks(path: str | Path) -> LoadResult[Truck]:
    """Load trucks and report malformed rows."""

    return _parse_file(path, "trucks")  # type: ignore[return-value]


def load_orders(path: str | Path) -> LoadResult[Order]:
    """Load orders and report malformed rows."""

    return _parse_file(path, "orders")  # type: ignore[return-value]
