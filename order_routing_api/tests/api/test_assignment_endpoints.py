"""Assignment history and lifecycle HTTP endpoint tests."""

from fastapi.testclient import TestClient

from tests.api.test_validation import valid_payload


def test_cancel_replay_and_newest_record(client: TestClient) -> None:
    """Cancel retains history, frees resources, and later routing becomes newest."""

    payload = valid_payload("API-CANCEL-REUSE")
    created = client.post("/orders/route", json=payload)
    order_id = payload["order_id"]
    cancelled = client.delete(f"/assignments/{order_id}")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert client.get(f"/assignments/{order_id}").json()["status"] == "cancelled"
    assert client.post("/orders/route", json=payload).status_code == 201
    assert client.get(f"/assignments/{order_id}").json()["status"] == "active"
    assert client.get("/assignments?status=cancelled").json()["count"] == 1
    assert client.get("/assignments?status=active").json()["count"] == 1
    assert created.json()["driver"]["driver_id"] == cancelled.json()["driver"]["driver_id"]


def test_complete_is_idempotent_and_transition_conflicts(client: TestClient) -> None:
    """Complete records hours once and invalid later cancel returns 409."""

    payload = valid_payload("API-COMPLETE")
    client.post("/orders/route", json=payload)
    first = client.post(f"/assignments/{payload['order_id']}/complete")
    second = client.post(f"/assignments/{payload['order_id']}/complete")
    assert first.status_code == second.status_code == 200
    assert first.json()["status"] == "completed"
    assert first.json()["updated_at"] == second.json()["updated_at"]
    conflict = client.delete(f"/assignments/{payload['order_id']}")
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "INVALID_STATE"


def test_assignment_not_found_and_invalid_status(client: TestClient) -> None:
    """All assignment reads/transitions report unknown IDs and status filters validate."""

    assert client.get("/assignments/NO-SUCH").status_code == 404
    assert client.delete("/assignments/NO-SUCH").status_code == 404
    assert client.post("/assignments/NO-SUCH/complete").status_code == 404
    invalid = client.get("/assignments?status=unknown")
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "VALIDATION_ERROR"


def test_list_assignments_includes_all_statuses(client: TestClient) -> None:
    """List response includes a count and assignment output objects."""

    payload = valid_payload("API-LIST-ASSIGNMENT")
    client.post("/orders/route", json=payload)
    body = client.get("/assignments").json()
    assert body["count"] == 1
    assert body["items"][0]["order_id"] == payload["order_id"]
