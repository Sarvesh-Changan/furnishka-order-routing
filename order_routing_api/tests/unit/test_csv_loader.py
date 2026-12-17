"""CSV parsing and row quarantine behavior."""

from pathlib import Path

import pytest

from app.infra.csv_loader import DataFileError, load_drivers, load_orders, load_trucks


DATA = Path(__file__).resolve().parents[2] / "data"
DRIVER_HEADER = (
    "driver_id,name,licence_class,hazmat_certified,depot,hours_driven_today,on_duty,rating"
)
TRUCK_HEADER = (
    "truck_id,type,capacity_kg,capacity_m3,gvw_kg,refrigerated,hazmat_approved,depot,status"
)
ORDER_HEADER = ("order_id,customer,pickup_lat,pickup_lon,drop_lat,drop_lon,weight_kg,volume_m3,"
                "temp_controlled,hazmat,priority")


def write_csv(tmp_path: Path, name: str, header: str, rows: list[str]) -> Path:
    """Write a small CSV fixture."""

    path = tmp_path / name
    path.write_text(header + "\n" + "\n".join(rows) + "\n", encoding="utf-8-sig")
    return path


def test_provided_data_quality() -> None:
    """Provided sample files have the expected quality issues."""

    drivers = load_drivers(DATA / "drivers.csv")
    trucks = load_trucks(DATA / "trucks.csv")
    orders = load_orders(DATA / "orders.csv")
    assert (drivers.rows_read, len(drivers.records), drivers.quarantined_rows) == (30, 30, 0)
    assert (trucks.rows_read, len(trucks.records), trucks.quarantined_rows) == (32, 32, 0)
    assert sum(item.status.value == "maintenance" for item in trucks.records) == 2
    assert (orders.rows_read, len(orders.records), orders.quarantined_rows) == (30, 27, 3)
    assert {issue.record_id for issue in orders.errors} == {"O0001", "O0028"}
    assert {issue.field for issue in orders.errors if issue.record_id == "O0028"} == {
        "weight_kg", "volume_m3"
    }
    assert {issue.line for issue in orders.errors if issue.record_id == "O0001"} == {2, 31}
    assert {item.order_id for item in orders.records} >= {"O0020", "O0026", "O0027", "O0029"}


@pytest.mark.parametrize("header", [DRIVER_HEADER.replace(",rating", ""),
                                     DRIVER_HEADER.replace("rating", "depot")])
def test_fatal_header_errors(tmp_path: Path, header: str) -> None:
    """Missing columns and duplicate header names are fatal."""

    path = write_csv(tmp_path, "drivers.csv", header, [])
    with pytest.raises(DataFileError):
        load_drivers(path)


def test_missing_file_is_fatal(tmp_path: Path) -> None:
    """A missing CSV cannot be treated as an empty fleet."""

    with pytest.raises(DataFileError):
        load_drivers(tmp_path / "absent.csv")


def test_bom_whitespace_and_case_are_normalized(tmp_path: Path) -> None:
    """BOM, surrounding spaces, and enum/boolean case are accepted."""

    path = tmp_path / "drivers.csv"
    path.write_text("\ufeff" + DRIVER_HEADER + "\n D1 , Alice ,lmv,TRUE,del, 2 ,False,4.5\n",
                    encoding="utf-8")
    result = load_drivers(path)
    assert result.records[0].driver_id == "D1"
    assert result.records[0].licence_class.value == "LMV"
    assert result.records[0].depot.value == "DEL"
    assert result.records[0].hazmat_certified is True
    assert result.records[0].on_duty is False


@pytest.mark.parametrize(("field", "value", "code"), [
    ("hazmat_certified", "yes", "INVALID_BOOLEAN"),
    ("licence_class", "ABC", "INVALID_CHOICE"),
    ("hours_driven_today", "abc", "INVALID_NUMBER"),
    ("hours_driven_today", "nan", "INVALID_NUMBER"),
    ("hours_driven_today", "inf", "INVALID_NUMBER"),
    ("hours_driven_today", "25", "OUT_OF_RANGE"),
    ("rating", "5.1", "OUT_OF_RANGE"),
    ("name", "", "MISSING_VALUE"),
])
def test_driver_field_issues(tmp_path: Path, field: str, value: str, code: str) -> None:
    """Driver field validation reports the expected issue."""

    values = {"driver_id": "D1", "name": "Alice", "licence_class": "LMV",
              "hazmat_certified": "false", "depot": "DEL", "hours_driven_today": "0",
              "on_duty": "true", "rating": "4"}
    values[field] = value
    row = ",".join(values[name] for name in DRIVER_HEADER.split(","))
    result = load_drivers(write_csv(tmp_path, "drivers.csv", DRIVER_HEADER, [row]))
    assert code in {issue.code for issue in result.errors}
    assert result.quarantined_rows == 1


@pytest.mark.parametrize(("field", "value"), [
    ("capacity_kg", "0"), ("capacity_m3", "-1"), ("gvw_kg", "0")
])
def test_truck_positive_ranges(tmp_path: Path, field: str, value: str) -> None:
    """Truck capacities and gross vehicle weight must be positive."""

    values = {"truck_id": "T1", "type": "van", "capacity_kg": "100",
              "capacity_m3": "2", "gvw_kg": "200", "refrigerated": "false",
              "hazmat_approved": "false", "depot": "DEL", "status": "available"}
    values[field] = value
    row = ",".join(values[name] for name in TRUCK_HEADER.split(","))
    result = load_trucks(write_csv(tmp_path, "trucks.csv", TRUCK_HEADER, [row]))
    assert any(issue.code == "OUT_OF_RANGE" and issue.field == field for issue in result.errors)


@pytest.mark.parametrize(("field", "value", "code"), [
    ("weight_kg", "0", "OUT_OF_RANGE"), ("volume_m3", "-1", "OUT_OF_RANGE"),
    ("pickup_lat", "91", "OUT_OF_RANGE"), ("drop_lon", "181", "OUT_OF_RANGE"),
    ("hazmat", "yes", "INVALID_BOOLEAN"), ("priority", "urgent", "INVALID_CHOICE"),
])
def test_order_field_issues(tmp_path: Path, field: str, value: str, code: str) -> None:
    """Order values are format-checked without applying routing rules."""

    values = dict(zip(ORDER_HEADER.split(","), ["O1", "", "1", "2", "3", "4", "5", "6",
                                              "false", "false", "standard"]))
    values[field] = value
    row = ",".join(values[name] for name in ORDER_HEADER.split(","))
    result = load_orders(write_csv(tmp_path, "orders.csv", ORDER_HEADER, [row]))
    assert code in {issue.code for issue in result.errors}
    if field == "customer":
        assert result.records[0].customer is None


def test_extra_columns_and_malformed_rows(tmp_path: Path) -> None:
    """Unexpected headers warn, while extra row cells quarantine the row."""

    header = DRIVER_HEADER + ",extra"
    good = "D1,A,LMV,false,DEL,0,true,4,ignored"
    bad = "D2,B,LMV,false,DEL,0,true,4,ignored,overflow"
    result = load_drivers(write_csv(tmp_path, "drivers.csv", header, [good, bad]))
    assert len(result.records) == 1
    assert any(issue.code == "UNEXPECTED_COLUMN" and issue.line == 1 for issue in result.warnings)
    assert any(issue.code == "MALFORMED_ROW" and issue.line == 3 for issue in result.errors)


def test_short_row_blank_lines_and_physical_line_numbers(tmp_path: Path) -> None:
    """Blank lines are skipped and short rows use physical line numbers."""

    path = tmp_path / "drivers.csv"
    path.write_text(DRIVER_HEADER + "\n\nD1,A,LMV\n", encoding="utf-8")
    result = load_drivers(path)
    assert result.rows_read == 1
    assert result.issues[0].line == 3
    assert result.issues[0].code == "MISSING_VALUE"


def test_duplicate_ids_identical_and_conflicting(tmp_path: Path) -> None:
    """Identical duplicates keep the first, conflicts quarantine every copy."""

    good = "D1,A,LMV,false,DEL,0,true,4"
    identical = load_drivers(write_csv(tmp_path, "same.csv", DRIVER_HEADER, [good, good]))
    assert len(identical.records) == 1
    assert [issue.code for issue in identical.warnings] == ["DUPLICATE_ID_IDENTICAL"]
    conflicting = load_drivers(write_csv(tmp_path, "conflict.csv", DRIVER_HEADER,
                                        [good, good.replace(",4", ",3")]))
    assert not conflicting.records
    conflict_lines = {
        issue.line for issue in conflicting.errors
        if issue.code == "DUPLICATE_ID_CONFLICT"
    }
    assert conflict_lines == {2, 3}


def test_multiple_field_issues_are_collected(tmp_path: Path) -> None:
    """A row reports all independent invalid fields."""

    row = "D1,,bad,yes,XXX,abc,maybe,9"
    result = load_drivers(write_csv(tmp_path, "drivers.csv", DRIVER_HEADER, [row]))
    codes = {issue.code for issue in result.errors}
    assert {"MISSING_VALUE", "INVALID_CHOICE", "INVALID_BOOLEAN", "INVALID_NUMBER",
            "OUT_OF_RANGE"} <= codes
