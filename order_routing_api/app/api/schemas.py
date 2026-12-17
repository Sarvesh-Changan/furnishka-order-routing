"""Pydantic request and response schemas for the HTTP API."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator

from app.domain.models import (
    AssignmentStatus, Depot, Driver, LicenceClass, Location, Order, Priority, Truck,
)
from app.services.routing_service import AssignmentView, FleetItem


class OrderIn(BaseModel):
    """Strict order request schema; JSON names mirror the orders CSV columns."""

    model_config = ConfigDict(extra="ignore")

    order_id: str = Field(min_length=1, max_length=64)
    customer: str | None = Field(default=None, max_length=100)
    pickup_lat: float = Field(strict=True, ge=-90, le=90, allow_inf_nan=False)
    pickup_lon: float = Field(strict=True, ge=-180, le=180, allow_inf_nan=False)
    drop_lat: float = Field(strict=True, ge=-90, le=90, allow_inf_nan=False)
    drop_lon: float = Field(strict=True, ge=-180, le=180, allow_inf_nan=False)
    weight_kg: float = Field(strict=True, gt=0, allow_inf_nan=False)
    volume_m3: float = Field(strict=True, gt=0, allow_inf_nan=False)
    temp_controlled: StrictBool
    hazmat: StrictBool
    priority: Literal["express", "standard"]

    @field_validator("order_id")
    @classmethod
    def strip_order_id(cls, value: str) -> str:
        """Strip order IDs and reject values that become empty."""

        stripped = value.strip()
        if not stripped:
            raise ValueError("must not be empty or whitespace")
        return stripped

    @field_validator("customer")
    @classmethod
    def strip_customer(cls, value: str | None) -> str | None:
        """Strip optional customer names and normalize empty text to null."""

        if value is None:
            return None
        return value.strip() or None

    def to_order(self) -> Order:
        """Convert this validated request into the domain model."""

        return Order(
            order_id=self.order_id, customer=self.customer,
            pickup=Location(self.pickup_lat, self.pickup_lon),
            drop=Location(self.drop_lat, self.drop_lon), weight_kg=self.weight_kg,
            volume_m3=self.volume_m3, temp_controlled=self.temp_controlled,
            hazmat=self.hazmat, priority=Priority(self.priority),
        )


class DriverOut(BaseModel):
    """Public driver representation."""

    driver_id: str
    name: str
    licence_class: LicenceClass
    hazmat_certified: bool
    depot: Depot
    hours_driven_today: float
    on_duty: bool
    rating: float
    available: bool


class TruckOut(BaseModel):
    """Public truck representation."""

    truck_id: str
    truck_type: str
    capacity_kg: float
    capacity_m3: float
    gvw_kg: float
    refrigerated: bool
    hazmat_approved: bool
    depot: Depot
    status: str
    available: bool


class AssignmentDriverOut(BaseModel):
    """Driver details embedded in an assignment response."""

    driver_id: str
    name: str
    licence_class: LicenceClass
    hazmat_certified: bool
    rating: float
    depot: Depot


class AssignmentTruckOut(BaseModel):
    """Truck details embedded in an assignment response."""

    truck_id: str
    truck_type: str
    capacity_kg: float
    capacity_m3: float
    gvw_kg: float
    refrigerated: bool
    hazmat_approved: bool
    depot: Depot


class DistanceOut(BaseModel):
    """Rounded distances stored in an assignment response."""

    depot_to_pickup: float
    pickup_to_drop: float
    total: float


class ReasonOut(BaseModel):
    """Human-readable routing choice explanation."""

    summary: str
    details: dict[str, object]


class AssignmentOut(BaseModel):
    """Public assignment representation."""

    order_id: str
    status: AssignmentStatus
    driver: AssignmentDriverOut
    truck: AssignmentTruckOut
    depot: Depot
    distance_km: DistanceOut
    estimated_hours: float
    reason: ReasonOut
    created_at: str
    updated_at: str


class RouteResponse(AssignmentOut):
    """Successful route response with replay metadata."""

    idempotent_replay: bool


def driver_out(item: FleetItem) -> DriverOut:
    """Build a driver response from an availability-aware item."""

    driver = item.item
    assert isinstance(driver, Driver)
    return DriverOut(
        driver_id=driver.driver_id, name=driver.name, licence_class=driver.licence_class,
        hazmat_certified=driver.hazmat_certified, depot=driver.depot,
        hours_driven_today=driver.hours_driven_today, on_duty=driver.on_duty,
        rating=driver.rating, available=item.available,
    )


def truck_out(item: FleetItem) -> TruckOut:
    """Build a truck response from an availability-aware item."""

    truck = item.item
    assert isinstance(truck, Truck)
    return TruckOut(
        truck_id=truck.truck_id, truck_type=truck.truck_type,
        capacity_kg=truck.capacity_kg, capacity_m3=truck.capacity_m3,
        gvw_kg=truck.gvw_kg, refrigerated=truck.refrigerated,
        hazmat_approved=truck.hazmat_approved, depot=truck.depot,
        status=truck.status.value, available=item.available,
    )


def assignment_out(view: AssignmentView) -> AssignmentOut:
    """Build an assignment output with API-only numeric rounding."""

    assignment = view.assignment
    base = {
        "order_id": assignment.order_id, "status": assignment.status,
        "driver": AssignmentDriverOut(
            driver_id=view.driver.driver_id, name=view.driver.name,
            licence_class=view.driver.licence_class,
            hazmat_certified=view.driver.hazmat_certified, rating=view.driver.rating,
            depot=view.driver.depot,
        ),
        "truck": AssignmentTruckOut(
            truck_id=view.truck.truck_id, truck_type=view.truck.truck_type,
            capacity_kg=view.truck.capacity_kg, capacity_m3=view.truck.capacity_m3,
            gvw_kg=view.truck.gvw_kg, refrigerated=view.truck.refrigerated,
            hazmat_approved=view.truck.hazmat_approved, depot=view.truck.depot,
        ),
        "depot": assignment.depot,
        "distance_km": DistanceOut(
            depot_to_pickup=round(assignment.depot_to_pickup_km, 2),
            pickup_to_drop=round(assignment.pickup_to_drop_km, 2),
            total=round(assignment.depot_to_pickup_km + assignment.pickup_to_drop_km, 2),
        ),
        "estimated_hours": round(assignment.est_hours, 2),
        "reason": ReasonOut(summary=str(assignment.reason["summary"]),
                            details=dict(assignment.reason["details"])),
        "created_at": assignment.created_at, "updated_at": assignment.updated_at,
    }
    return AssignmentOut(**base)


def route_response(view: AssignmentView, replay: bool) -> RouteResponse:
    """Build a route response with replay metadata and rounded values."""

    base = assignment_out(view).model_dump()
    return RouteResponse(**base, idempotent_replay=replay)
