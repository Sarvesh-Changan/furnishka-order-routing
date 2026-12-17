"""Immutable domain records for fleet and delivery data."""

from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Mapping


class Depot(StrEnum):
    """Supported fleet depots."""

    DEL = "DEL"
    BOM = "BOM"
    BLR = "BLR"
    HYD = "HYD"


class LicenceClass(StrEnum):
    """Driver licence classes."""

    LMV = "LMV"
    HMV = "HMV"


class TruckStatus(StrEnum):
    """Operational state of a truck."""

    AVAILABLE = "available"
    MAINTENANCE = "maintenance"


class Priority(StrEnum):
    """Order service priority."""

    EXPRESS = "express"
    STANDARD = "standard"


class AssignmentStatus(StrEnum):
    """Lifecycle state of a reservation."""

    ACTIVE = "active"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class Location:
    """Latitude and longitude in decimal degrees."""

    lat: float
    lon: float


DEPOT_LOCATIONS: Mapping[Depot, Location] = MappingProxyType(
    {
        Depot.DEL: Location(28.6139, 77.2090),
        Depot.BOM: Location(19.0760, 72.8777),
        Depot.BLR: Location(12.9716, 77.5946),
        Depot.HYD: Location(17.3850, 78.4867),
    }
)


@dataclass(frozen=True, slots=True)
class Driver:
    """A driver and their current shift qualifications."""

    driver_id: str
    name: str
    licence_class: LicenceClass
    hazmat_certified: bool
    depot: Depot
    hours_driven_today: float
    on_duty: bool
    rating: float


@dataclass(frozen=True, slots=True)
class Truck:
    """A truck and its delivery capabilities."""

    truck_id: str
    truck_type: str
    capacity_kg: float
    capacity_m3: float
    gvw_kg: float
    refrigerated: bool
    hazmat_approved: bool
    depot: Depot
    status: TruckStatus


@dataclass(frozen=True, slots=True)
class Order:
    """A customer delivery request."""

    order_id: str
    customer: str | None
    pickup: Location
    drop: Location
    weight_kg: float
    volume_m3: float
    temp_controlled: bool
    hazmat: bool
    priority: Priority


@dataclass(frozen=True, slots=True)
class Assignment:
    """Persisted delivery reservation with its immutable order payload."""

    id: int
    order_id: str
    status: AssignmentStatus
    driver_id: str
    truck_id: str
    depot: Depot
    order: Order
    payload_hash: str
    depot_to_pickup_km: float
    pickup_to_drop_km: float
    est_hours: float
    reason: dict[str, object]
    created_at: str
    updated_at: str
