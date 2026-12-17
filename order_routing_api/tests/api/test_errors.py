"""Uniform HTTP error response tests."""

from fastapi.testclient import TestClient


def test_not_found_and_method_not_allowed_error_shapes(client: TestClient) -> None:
    """404 and 405 responses use the standard error envelope."""

    missing = client.get("/not-a-route")
    method = client.put("/health")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "NOT_FOUND"
    assert method.status_code == 405
    assert method.json()["error"]["code"] == "METHOD_NOT_ALLOWED"


def test_unexpected_error_has_generic_body(tmp_path) -> None:
    """An unexpected failure contains no server traceback or exception detail."""

    from fastapi.testclient import TestClient

    from app.config import Settings
    from app.main import create_app
    from app.services.routing_service import RoutingService

    app = create_app(Settings(db_path=str(tmp_path / "error.db"), data_dir="data"))
    with TestClient(app, raise_server_exceptions=False) as client:
        original = RoutingService.route_order

        def fail(self, order):
            raise RuntimeError("private traceback detail")

        RoutingService.route_order = fail
        try:
            response = client.post("/orders/route", json={
                "order_id": "ERR", "pickup_lat": 28, "pickup_lon": 77, "drop_lat": 28,
                "drop_lon": 77, "weight_kg": 1, "volume_m3": 1,
                "temp_controlled": False, "hazmat": False, "priority": "standard",
            })
        finally:
            RoutingService.route_order = original
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "private traceback detail" not in response.text
