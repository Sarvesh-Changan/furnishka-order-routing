"""Domain model immutability and enum tests."""

from dataclasses import FrozenInstanceError

import pytest

from app.domain.models import (
    DEPOT_LOCATIONS, Depot, Driver, LicenceClass, Location, Priority, TruckStatus,
)


def test_enum_values_match_csv() -> None:
    """Enums expose the exact data file spellings."""

    assert [item.value for item in Depot] == ["DEL", "BOM", "BLR", "HYD"]
    assert [item.value for item in LicenceClass] == ["LMV", "HMV"]
    assert [item.value for item in TruckStatus] == ["available", "maintenance"]
    assert [item.value for item in Priority] == ["express", "standard"]


def test_models_are_frozen() -> None:
    """Domain records reject field reassignment."""

    location = Location(1.0, 2.0)
    with pytest.raises(FrozenInstanceError):
        location.lat = 3.0  # type: ignore[misc]
    driver = Driver("D1", "A", LicenceClass.LMV, False, Depot.DEL, 0.0, True, 4.0)
    with pytest.raises(FrozenInstanceError):
        driver.name = "B"  # type: ignore[misc]


def test_depot_locations_are_exact_and_read_only() -> None:
    """Depot coordinates match the specification and cannot be changed."""

    assert DEPOT_LOCATIONS == {
        Depot.DEL: Location(28.6139, 77.2090),
        Depot.BOM: Location(19.0760, 72.8777),
        Depot.BLR: Location(12.9716, 77.5946),
        Depot.HYD: Location(17.3850, 78.4867),
    }
    with pytest.raises(TypeError):
        DEPOT_LOCATIONS[Depot.DEL] = Location(0, 0)  # type: ignore[index]
