"""Canonical order serialization and payload identity tests."""

from dataclasses import replace

from app.domain.serialization import order_from_dict, order_payload_hash, order_to_dict
from tests.helpers import make_order


def test_round_trip_and_numeric_canonicalization() -> None:
    """Serialization round-trips and numeric 5/5.0 forms hash equally."""

    order = make_order()
    data = order_to_dict(order)
    assert order_from_dict(data) == order
    assert order_payload_hash(order) == order_payload_hash(
        replace(order, weight_kg=int(order.weight_kg))
    )
