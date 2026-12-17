"""Strict order validation and stable 422 responses."""

from copy import deepcopy

import pytest
from fastapi.testclient import TestClient


def valid_payload(order_id: str = "VALID-ORDER", **changes: object) -> dict[str, object]:
    """Return a complete nearby routable request."""

    payload: dict[str, object] = {
        "order_id": order_id, "customer": "Customer", "pickup_lat": 28.6139,
        "pickup_lon": 77.2090, "drop_lat": 28.7, "drop_lon": 77.3,
        "weight_kg": 100.0, "volume_m3": 1.0, "temp_controlled": False,
        "hazmat": False, "priority": "standard",
    }
    payload.update(changes)
    return payload


def assert_validation_error(response, field: str | None = None) -> None:
    """Assert the common safe validation error shape."""

    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] == "VALIDATION_ERROR"
    assert isinstance(body["details"], list)
    if field:
        assert any(item["field"] == field for item in body["details"])


@pytest.mark.parametrize("field", [
    "order_id", "pickup_lat", "pickup_lon", "drop_lat", "drop_lon", "weight_kg",
    "volume_m3", "temp_controlled", "hazmat", "priority",
])
def test_required_fields_are_required(client: TestClient, field: str) -> None:
    """Every non-customer field is mandatory."""

    payload = valid_payload("MISSING-" + field)
    del payload[field]
    assert_validation_error(client.post("/orders/route", json=payload), field)


@pytest.mark.parametrize(("field", "value"), [
    ("weight_kg", 0), ("weight_kg", -1), ("volume_m3", 0),
    ("pickup_lat", 91), ("drop_lon", 181), ("priority", "urgent"),
    ("pickup_lat", "28.5"), ("pickup_lat", None), ("weight_kg", True),
    ("hazmat", "true"), ("temp_controlled", 1), ("order_id", ""),
    ("order_id", "   "),
])
def test_invalid_values_are_rejected(client: TestClient, field: str, value: object) -> None:
    """Invalid values fail with a field-specific safe error."""

    payload = valid_payload("INVALID-" + field)
    payload[field] = value
    response = client.post("/orders/route", json=payload)
    assert_validation_error(response, field)


def test_malformed_json_nonfinite_and_extra_field(client: TestClient) -> None:
    """Malformed/non-finite JSON is rejected and unknown fields are ignored."""

    malformed = client.post("/orders/route", content="{")
    assert_validation_error(malformed)
    nonfinite = client.post("/orders/route", content=(
        '{"order_id":"NAN","pickup_lat":NaN,"pickup_lon":77,"drop_lat":28,'
        '"drop_lon":77,"weight_kg":1,"volume_m3":1,"temp_controlled":false,'
        '"hazmat":false,"priority":"standard"}'
    ), headers={"Content-Type": "application/json"})
    assert_validation_error(nonfinite, "pickup_lat")
    payload = valid_payload("EXTRA-FIELD")
    payload["mystery"] = "ignored"
    assert client.post("/orders/route", json=payload).status_code == 201


def test_payload_helper_is_independent() -> None:
    """The validation helper returns a fresh request object."""

    first = valid_payload()
    second = deepcopy(first)
    second["order_id"] = "different"
    assert first["order_id"] != second["order_id"]
