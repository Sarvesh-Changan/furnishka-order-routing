"""Driver and truck listing endpoint tests."""

from fastapi.testclient import TestClient

from tests.api.test_validation import valid_payload


def test_fleet_lists_and_availability_filter(client: TestClient) -> None:
    """Fleet lists include availability and reflect new reservations."""

    drivers = client.get("/drivers")
    trucks = client.get("/trucks")
    assert drivers.status_code == trucks.status_code == 200
    assert drivers.json()["count"] == 30
    assert trucks.json()["count"] == 32
    selected = client.post("/orders/route", json=valid_payload("FLEET-FLIP"))
    assert selected.status_code == 201
    driver_id = selected.json()["driver"]["driver_id"]
    truck_id = selected.json()["truck"]["truck_id"]
    drivers = client.get("/drivers?available=false").json()["items"]
    trucks = client.get("/trucks?available=false").json()["items"]
    assert all(not item["available"] for item in drivers)
    assert all(not item["available"] for item in trucks)
    assert not any(item["driver_id"] == driver_id
                   for item in client.get("/drivers?available=true").json()["items"])
    assert not any(item["truck_id"] == truck_id
                   for item in client.get("/trucks?available=true").json()["items"])


def test_invalid_available_filter_is_422(client: TestClient) -> None:
    """Availability query parameters accept only booleans."""

    response = client.get("/drivers?available=maybe")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
