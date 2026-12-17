"""HTTP routes for order routing and fleet inspection."""

from fastapi import APIRouter, HTTPException, Query, Request, Response

from app.api.schemas import (
    AssignmentOut, DriverOut, OrderIn, RouteResponse, TruckOut, assignment_out,
    driver_out, route_response, truck_out,
)
from app.domain.engine import RuleBreakdown
from app.domain.models import AssignmentStatus
from app.services.assignment_service import AssignmentService
from app.services.routing_service import RoutingService

router = APIRouter()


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


@router.post("/orders/route", response_model=RouteResponse)
def route_order(payload: OrderIn, request: Request, response: Response) -> RouteResponse:
    """Reserve the best valid truck and driver for one delivery order."""

    service = _service(request)
    outcome = service.route_order(payload.to_order())
    if outcome.kind == "unroutable":
        report = outcome.decision.blocked
        details = {
            "order_id": payload.order_id,
            "eligible_trucks": report.eligible_trucks,
            "eligible_drivers": report.eligible_drivers,
            "eligible_pairs": report.eligible_pairs,
            "total_trucks": report.total_trucks,
            "total_drivers": report.total_drivers,
            "nearest_depot": report.nearest_depot.value,
            "nearest_depot_km": report.nearest_depot_km,
            "blocking_rules": [_breakdown(item) for item in report.rules],
        }
        raise HTTPException(status_code=409, detail={
            "code": "UNROUTABLE", "message": report.summary, "details": details,
        })
    response.status_code = 201 if outcome.kind == "created" else 200
    view = service.assignment_view(outcome.assignment)
    return route_response(view, replay=outcome.kind == "replayed")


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
