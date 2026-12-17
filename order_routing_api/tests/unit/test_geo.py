"""Great-circle distance tests."""

import math

import pytest

from app.domain.geo import haversine_km
from app.domain.models import DEPOT_LOCATIONS, Depot, Location


def test_haversine_boundaries_and_known_distances() -> None:
    """Distance is symmetric and matches known spherical distances."""

    origin = Location(0, 0)
    assert haversine_km(origin, origin) == 0
    assert haversine_km(origin, Location(0, 180)) == pytest.approx(math.pi * 6371, abs=0.1)
    assert haversine_km(origin, Location(1, 0)) == pytest.approx(111.195, abs=0.01)
    assert haversine_km(origin, Location(1, 2)) == pytest.approx(
        haversine_km(Location(1, 2), origin)
    )
    assert haversine_km(DEPOT_LOCATIONS[Depot.DEL], DEPOT_LOCATIONS[Depot.BOM]) == pytest.approx(
        1148, abs=5
    )
