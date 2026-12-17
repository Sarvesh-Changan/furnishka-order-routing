"""HTTP routes for order routing and fleet inspection."""

import json
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import TypeAdapter, ValidationError

from app.api.schemas import (
    AssignmentOut, OrderIn, RouteResponse, assignment_out,
    driver_out, route_response, truck_out,
)
from app.domain.engine import RuleBreakdown
from app.domain.models import AssignmentStatus
from app.services.assignment_service import AssignmentService
from app.domain.serialization import order_payload_hash
from app.services.routing_service import RoutingService

router = APIRouter()
_ORDER_ADAPTER = TypeAdapter(OrderIn)


def _service(request: Request) -> RoutingService:
    """Fetch the application-scoped routing service."""

    return request.app.state.routing_service


def _assignment_service(request: Request) -> AssignmentService:
    """Fetch the application-scoped assignment service."""

    return request.app.state.assignment_service


def _breakdown(item: RuleBreakdown) -> dict[str, object]:
    """Serialize one engine rule breakdown for an HTTP error."""

    return {
        "rule": item.rule.value, "rule_id": item.rule_id, "applies_to": item.applies_to,
        "rejected_count": item.rejected_count, "evaluated_count": item.evaluated_count,
        "sample_ids": list(item.sample_ids), "message": item.message,
    }


def _blocked_error(order_id: str, decision) -> dict[str, object]:
    """Build the shared unroutable error object for one or batch routing."""

    report = decision.blocked
    return {
        "code": "UNROUTABLE", "message": report.summary, "details": {
            "order_id": order_id, "eligible_trucks": report.eligible_trucks,
            "eligible_drivers": report.eligible_drivers, "eligible_pairs": report.eligible_pairs,
            "total_trucks": report.total_trucks, "total_drivers": report.total_drivers,
            "nearest_depot": report.nearest_depot.value,
            "nearest_depot_km": report.nearest_depot_km,
            "blocking_rules": [_breakdown(item) for item in report.rules],
        },
    }


@router.post("/orders/route", response_model=RouteResponse)
def route_order(payload: OrderIn, request: Request, response: Response) -> RouteResponse:
    """Reserve the best valid truck and driver for one delivery order."""

    service = _service(request)
    outcome = service.route_order(payload.to_order())
    if outcome.kind == "unroutable":
        raise HTTPException(status_code=409, detail=_blocked_error(
            payload.order_id, outcome.decision))
    response.status_code = 201 if outcome.kind == "created" else 200
    view = service.assignment_view(outcome.assignment)
    return route_response(view, replay=outcome.kind == "replayed")


@router.post("/orders/route-batch")
def route_batch(payload: dict[str, Any], request: Request) -> dict[str, object]:
    """Validate and route up to 100 orders independently in one database transaction."""

    raw_orders = payload.get("orders")
    if not isinstance(raw_orders, list) or not 1 <= len(raw_orders) <= 100:
        raise HTTPException(status_code=422, detail={
            "code": "VALIDATION_ERROR",
            "message": "orders must be a list containing between 1 and 100 items.",
            "details": [{"field": "orders", "issue": "must contain 1 to 100 objects"}],
        })

    prepared: dict[int, dict[str, Any]] = {}
    seen: dict[str, int] = {}
    routable: list[tuple[int, OrderIn]] = []
    for index, raw in enumerate(raw_orders):
        order_id = raw.get("order_id") if isinstance(raw, dict) else None
        if isinstance(order_id, str):
            order_id = order_id.strip() or None
        else:
            order_id = None
        try:
            validated = _ORDER_ADAPTER.validate_python(raw)
            order = validated.to_order()
            order_id = order.order_id
            payload_hash = order_payload_hash(order)
            errors = None
        except ValidationError as exc:
            validated = None
            order = None
            payload_hash = json.dumps(raw, sort_keys=True, separators=(",", ":"),
                                      ensure_ascii=False, default=str)
            errors = [{
                "field": ".".join(str(part) for part in item.get("loc", ())),
                "issue": str(item.get("msg", "invalid value")),
            } for item in exc.errors()]
        if order_id is not None and order_id in seen:
            first_index = seen[order_id]
            first_hash = prepared[first_index]["payload_hash"]
            if payload_hash == first_hash:
                prepared[index] = {"order_id": order_id, "duplicate_of_index": first_index,
                                   "payload_hash": payload_hash}
            else:
                prepared[index] = {
                    "index": index, "order_id": order_id, "outcome": "conflict",
                    "assignment": None,
                    "error": {"code": "ORDER_ID_CONFLICT",
                              "message": (
                                  f"order_id {order_id} has conflicting payloads in this batch."
                              ),
                              "details": {"duplicate_of_index": first_index}},
                    "duplicate_of_index": first_index, "payload_hash": payload_hash,
                }
            continue
        if order_id is not None:
            seen[order_id] = index
        if errors is None:
            prepared[index] = {"index": index, "order_id": order_id,
                               "payload_hash": payload_hash, "outcome": None}
            routable.append((index, validated))
        else:
            prepared[index] = {
                "index": index, "order_id": order_id, "payload_hash": payload_hash,
                "outcome": "invalid", "assignment": None,
                "error": {"code": "VALIDATION_ERROR", "message": "Order validation failed.",
                          "details": errors}, "duplicate_of_index": None,
            }

    result = _service(request).route_batch(
        [(index, order.to_order()) for index, order in routable]
    )
    for index, outcome in result.outcomes.items():
        entry = prepared[index]
        if outcome.kind == "unroutable":
            entry["outcome"] = "unroutable"
            entry["assignment"] = None
            entry["error"] = _blocked_error(entry["order_id"], outcome.decision)
        else:
            entry["outcome"] = "replayed" if outcome.kind == "replayed" else "assigned"
            entry["assignment"] = assignment_out(
                _service(request).assignment_view(outcome.assignment)).model_dump()
            entry["error"] = None
        entry["duplicate_of_index"] = None

    for index, entry in list(prepared.items()):
        duplicate_of = entry.get("duplicate_of_index")
        if duplicate_of is not None and entry.get("outcome") is None:
            first = prepared[duplicate_of]
            prepared[index] = {
                "index": index, "order_id": entry["order_id"],
                "outcome": first["outcome"], "assignment": first.get("assignment"),
                "error": first.get("error"), "duplicate_of_index": duplicate_of,
            }
    results = [{key: value for key, value in prepared[index].items()
                if key not in {"payload_hash"}} for index in range(len(raw_orders))]
    counts = {name: sum(item["outcome"] == name for item in results)
              for name in ("assigned", "replayed", "unroutable", "conflict", "invalid")}
    return {
        "summary": {"total": len(results), **counts},
        "processing_order": result.processing_order,
        "results": results,
    }


@router.get("/drivers")
def list_drivers(request: Request, available: bool | None = Query(default=None)
                 ) -> dict[str, object]:
    """List drivers, optionally filtered by live availability."""

    items = [driver_out(item) for item in _service(request).list_drivers(available)]
    return {"count": len(items), "items": items}


@router.get("/trucks")
def list_trucks(request: Request, available: bool | None = Query(default=None)
                ) -> dict[str, object]:
    """List trucks, optionally filtered by live availability."""

    items = [truck_out(item) for item in _service(request).list_trucks(available)]
    return {"count": len(items), "items": items}


@router.get("/assignments")
def list_assignments(request: Request, status: AssignmentStatus | None = Query(default=None)
                     ) -> dict[str, object]:
    """List assignment history, optionally filtered by lifecycle state."""

    items = [assignment_out(item) for item in
             _assignment_service(request).list_assignments(status)]
    return {"count": len(items), "items": items}


@router.get("/assignments/{order_id}", response_model=AssignmentOut)
def get_assignment(order_id: str, request: Request) -> AssignmentOut:
    """Return the newest assignment record for an order ID."""

    return assignment_out(_assignment_service(request).get_assignment(order_id))


@router.delete("/assignments/{order_id}", response_model=AssignmentOut)
def cancel_assignment(order_id: str, request: Request) -> AssignmentOut:
    """Cancel an active assignment."""

    return assignment_out(_assignment_service(request).cancel(order_id))


@router.post("/assignments/{order_id}/complete", response_model=AssignmentOut)
def complete_assignment(order_id: str, request: Request) -> AssignmentOut:
    """Complete an active assignment and record its driving hours."""

    return assignment_out(_assignment_service(request).complete(order_id))
