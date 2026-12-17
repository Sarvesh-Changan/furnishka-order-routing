"""Exercise each public API endpoint against a running service."""

import os
import sys
import uuid

import httpx

BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000").rstrip("/")


def main() -> int:
    """Run sequential API checks and return nonzero if any check fails."""

    suffix = uuid.uuid4().hex[:12]
    payload = {
        "order_id": f"SMOKE-ROUTE-{suffix}",
        "customer": "Smoke check",
        "pickup_lat": 28.6139,
        "pickup_lon": 77.209,
        "drop_lat": 28.7,
        "drop_lon": 77.3,
        "weight_kg": 100,
        "volume_m3": 1,
        "temp_controlled": False,
        "hazmat": False,
        "priority": "standard",
    }
    heavy = dict(payload, order_id=f"SMOKE-HEAVY-{suffix}", weight_kg=999999)
    batch_order = dict(payload, order_id=f"SMOKE-BATCH-{suffix}")
    checks: list[tuple[str, bool, str]] = []
    route_body: dict[str, object] = {}
    batch_body: dict[str, object] = {}

    def record(
        name: str, response: httpx.Response, expected: int
    ) -> dict[str, object]:
        ok = response.status_code == expected
        detail = f"HTTP {response.status_code}, expected {expected}"
        checks.append((name, ok, detail))
        try:
            body = response.json()
        except ValueError:
            body = {}
        return body if isinstance(body, dict) else {}

    try:
        with httpx.Client(base_url=BASE_URL, timeout=10.0) as client:
            response = client.get("/health")
            health = record("health", response, 200)
            checks[-1] = ("health", checks[-1][1] and health.get("status") == "ok",
                          "status is ok" if health.get("status") == "ok" else "unexpected body")

            drivers = record("list drivers", client.get("/drivers"), 200)
            checks[-1] = ("list drivers", checks[-1][1] and "items" in drivers, "items present")
            trucks = record("list trucks", client.get("/trucks"), 200)
            checks[-1] = ("list trucks", checks[-1][1] and "items" in trucks, "items present")

            route_body = record("route order", client.post("/orders/route", json=payload), 201)
            checks[-1] = ("route order", checks[-1][1] and "driver" in route_body,
                          "assignment returned")
            replay = record("replay order", client.post("/orders/route", json=payload), 200)
            checks[-1] = ("replay order", checks[-1][1] and replay.get("idempotent_replay") is True,
                          "idempotent replay returned")

            blocked = record("unroutable order", client.post("/orders/route", json=heavy), 409)
            checks[-1] = ("unroutable order", checks[-1][1] and "error" in blocked,
                          "structured error returned")

            batch_body = record(
                "route batch",
                client.post("/orders/route-batch", json={"orders": [batch_order]}),
                200,
            )
            checks[-1] = ("route batch", checks[-1][1]
                          and batch_body.get("summary", {}).get("assigned") == 1,
                          "one batch assignment returned")

            assignments = record("list assignments", client.get("/assignments"), 200)
            checks[-1] = ("list assignments", checks[-1][1]
                          and assignments.get("count", 0) >= 2, "assignment history returned")

            route_id = str(route_body.get("order_id", payload["order_id"]))
            fetched = record("get assignment", client.get(f"/assignments/{route_id}"), 200)
            checks[-1] = ("get assignment", checks[-1][1]
                          and fetched.get("order_id") == route_id, "assignment returned")

            completed = record(
                "complete assignment",
                client.post(f"/assignments/{route_id}/complete"),
                200,
            )
            checks[-1] = ("complete assignment", checks[-1][1]
                          and completed.get("status") == "completed", "completed status returned")

            batch_results = batch_body.get("results", [])
            batch_id = (batch_results[0].get("order_id") if batch_results
                        and isinstance(batch_results[0], dict) else batch_order["order_id"])
            cancelled = record(
                "cancel assignment",
                client.delete(f"/assignments/{batch_id}"),
                200,
            )
            checks[-1] = ("cancel assignment", checks[-1][1]
                          and cancelled.get("status") == "cancelled", "cancelled status returned")
    except httpx.HTTPError as exc:
        checks.append(("connect to API", False, str(exc)))

    for name, passed, detail in checks:
        print(f"{'PASS' if passed else 'FAIL'} {name}: {detail}")
    return 0 if checks and all(passed for _, passed, _ in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
