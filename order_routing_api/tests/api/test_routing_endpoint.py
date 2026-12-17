"""POST /orders/route behavior and response contract."""

from fastapi.testclient import TestClient
from pathlib import Path

from tests.api.test_validation import valid_payload
from app.infra.csv_loader import load_orders

DATA = Path(__file__).resolve().parents[2] / "data"


def test_route_creates_then_replays(client: TestClient) -> None:
    """Successful assignments include explanations and identical retries replay."""

    payload = valid_payload("API-ROUTE-1")
    created = client.post("/orders/route", json=payload)
    replay = client.post("/orders/route", json=payload)
    assert created.status_code == 201
    body = created.json()
    assert body["idempotent_replay"] is False
    assert {"driver", "truck", "estimated_hours", "distance_km", "reason"} <= body.keys()
    assert {"summary", "details"} <= body["reason"].keys()
    assert replay.status_code == 200
    assert replay.json()["idempotent_replay"] is True
    assert replay.json()["driver"] == body["driver"]
    assert replay.json()["truck"] == body["truck"]


def test_changed_payload_conflicts_and_unroutable_is_structured(client: TestClient) -> None:
    """Changed IDs conflict and heavy orders return blocking rule details."""

    payload = valid_payload("API-CONFLICT-1")
    assert client.post("/orders/route", json=payload).status_code == 201
    changed = dict(payload, weight_kg=payload["weight_kg"] + 1)
    response = client.post("/orders/route", json=changed)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "ORDER_ID_CONFLICT"
    heavy = valid_payload("API-HEAVY-1", weight_kg=999999)
    blocked = client.post("/orders/route", json=heavy)
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "UNROUTABLE"
    assert "WEIGHT_CAPACITY" in {
        item["rule"] for item in blocked.json()["error"]["details"]["blocking_rules"]
    }


def test_unroutable_attempt_is_re_evaluated(client: TestClient) -> None:
    """An unroutable attempt leaves the ID available for a valid retry."""

    payload = valid_payload("API-RETRY-UNROUTABLE", weight_kg=999999)
    assert client.post("/orders/route", json=payload).status_code == 409
    payload["weight_kg"] = 10
    assert client.post("/orders/route", json=payload).status_code == 201


def test_sample_unroutable_orders_name_expected_rules(client: TestClient) -> None:
    """Sample requests surface weight, volume, hazmat, and hours blockers."""

    samples = {item.order_id: item for item in load_orders(DATA / "orders.csv").records}
    expected = {
        "O0026": "WEIGHT_CAPACITY", "O0020": "VOLUME_CAPACITY",
        "O0027": "DRIVER_NOT_HAZMAT_CERTIFIED", "O0029": "DRIVING_HOURS_EXCEEDED",
    }
    for order_id, code in expected.items():
        order = samples[order_id]
        payload = {
            "order_id": "API-" + order_id, "customer": order.customer,
            "pickup_lat": order.pickup.lat, "pickup_lon": order.pickup.lon,
            "drop_lat": order.drop.lat, "drop_lon": order.drop.lon,
            "weight_kg": order.weight_kg, "volume_m3": order.volume_m3,
            "temp_controlled": order.temp_controlled, "hazmat": order.hazmat,
            "priority": order.priority.value,
        }
        response = client.post("/orders/route", json=payload)
        assert response.status_code == 409
        assert code in {item["rule"] for item in
                        response.json()["error"]["details"]["blocking_rules"]}
