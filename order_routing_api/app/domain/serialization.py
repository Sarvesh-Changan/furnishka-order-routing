"""Canonical JSON helpers for order payload storage and idempotency."""

import hashlib
import json
from typing import Any

from app.domain.models import Location, Order, Priority


def order_to_dict(order: Order) -> dict[str, Any]:
    """Convert an order into its canonical JSON-compatible representation."""

    return {
        "order_id": order.order_id,
        "customer": order.customer,
        "pickup": {"lat": float(order.pickup.lat), "lon": float(order.pickup.lon)},
        "drop": {"lat": float(order.drop.lat), "lon": float(order.drop.lon)},
        "weight_kg": float(order.weight_kg),
        "volume_m3": float(order.volume_m3),
        "temp_controlled": order.temp_controlled,
        "hazmat": order.hazmat,
        "priority": order.priority.value,
    }


def order_from_dict(data: dict[str, Any]) -> Order:
    """Restore an order from its serialized representation."""

    return Order(
        order_id=str(data["order_id"]), customer=data["customer"],
        pickup=Location(float(data["pickup"]["lat"]), float(data["pickup"]["lon"])),
        drop=Location(float(data["drop"]["lat"]), float(data["drop"]["lon"])),
        weight_kg=float(data["weight_kg"]), volume_m3=float(data["volume_m3"]),
        temp_controlled=bool(data["temp_controlled"]), hazmat=bool(data["hazmat"]),
        priority=Priority(data["priority"]),
    )


def order_payload_hash(order: Order) -> str:
    """Hash an order using compact, sorted canonical JSON."""

    payload = json.dumps(order_to_dict(order), sort_keys=True, separators=(",", ":"),
                         ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
