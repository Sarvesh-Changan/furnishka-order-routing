"""POST /orders/route-batch response, validation, and atomicity tests."""

from fastapi.testclient import TestClient

from app.infra.db import connect
from app.infra.repositories import AssignmentRepository
from tests.api.test_validation import valid_payload


def test_batch_processing_order_results_and_partial_outcomes(client: TestClient) -> None:
    """Processing uses priority order while results remain in input order."""

    standard = valid_payload("BATCH-STANDARD", weight_kg=500)
    express = valid_payload("BATCH-EXPRESS", weight_kg=200, priority="express")
    invalid = valid_payload("BATCH-INVALID", weight_kg=0)
    heavy = valid_payload("BATCH-HEAVY", weight_kg=999999)
    response = client.post("/orders/route-batch", json={
        "orders": [standard, invalid, heavy, express]
    })
    assert response.status_code == 200
    body = response.json()
    assert body["processing_order"][0] == 3
    assert [item["index"] for item in body["results"]] == [0, 1, 2, 3]
    assert body["results"][1]["outcome"] == "invalid"
    assert body["results"][2]["outcome"] == "unroutable"
    assert body["results"][2]["error"]["code"] == "UNROUTABLE"
    assert sum(body["summary"][name] for name in
               ("assigned", "replayed", "unroutable", "conflict", "invalid")) == 4


def test_batch_replay_duplicates_and_conflicts(client: TestClient) -> None:
    """Stored IDs replay, identical batch duplicates copy results, conflicts are reported."""

    existing = valid_payload("BATCH-EXISTING")
    assert client.post("/orders/route", json=existing).status_code == 201
    identical = valid_payload("BATCH-DUP")
    different = dict(identical, weight_kg=identical["weight_kg"] + 3)
    body = client.post("/orders/route-batch", json={"orders": [
        existing, identical, identical, different,
    ]}).json()
    assert body["results"][0]["outcome"] == "replayed"
    assert body["results"][1]["outcome"] == "assigned"
    assert body["results"][2]["outcome"] == "assigned"
    assert body["results"][2]["duplicate_of_index"] == 1
    assert body["results"][2]["assignment"] == body["results"][1]["assignment"]
    assert body["results"][3]["outcome"] == "conflict"
    assert body["results"][3]["error"]["code"] == "ORDER_ID_CONFLICT"


def test_batch_shape_and_size_validation(client: TestClient) -> None:
    """Body shape and list lengths outside 1..100 return standard 422 errors."""

    assert client.post("/orders/route-batch", json={"orders": []}).status_code == 422
    assert client.post("/orders/route-batch", json={"orders": [{}] * 101}).status_code == 422
    assert client.post("/orders/route-batch", json={}).status_code == 422
    assert client.post("/orders/route-batch", json=[]).status_code == 422


def test_batch_database_failure_is_atomic(client: TestClient, monkeypatch) -> None:
    """A database failure after one insert leaves no assignments persisted."""

    import sqlite3

    from app.services.routing_service import RoutingService

    settings = client.app.state.settings
    original = AssignmentRepository.insert
    calls = 0

    def fail_second(self, *args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise sqlite3.OperationalError("forced mid-batch failure")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(AssignmentRepository, "insert", fail_second)
    # The fixture's shared TestClient propagates unhandled server errors, so invoke a client
    # configured to return the generic server error while keeping the same initialized DB.
    with TestClient(client.app, raise_server_exceptions=False) as secondary:
        response = secondary.post("/orders/route-batch", json={"orders": [
            valid_payload("BATCH-ATOMIC-A"), valid_payload("BATCH-ATOMIC-B"),
        ]})
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    connection = connect(settings)
    try:
        assert connection.execute(
            "SELECT COUNT(*) FROM assignments WHERE order_id LIKE 'BATCH-ATOMIC-%'"
        ).fetchone()[0] == 0
    finally:
        connection.close()
