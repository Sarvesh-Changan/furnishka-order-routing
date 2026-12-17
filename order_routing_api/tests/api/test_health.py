"""Health endpoint tests."""

from fastapi.testclient import TestClient


def test_health_returns_ok(client: TestClient) -> None:
    """Return HTTP 200 and the expected health body."""
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
