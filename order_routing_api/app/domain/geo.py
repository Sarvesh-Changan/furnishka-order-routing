"""Geographic calculations for routing."""

import math

from app.domain.models import Location

EARTH_RADIUS_KM = 6371.0


def haversine_km(a: Location, b: Location) -> float:
    """Return great-circle distance between two coordinates in kilometres."""

    lat1, lat2 = math.radians(a.lat), math.radians(b.lat)
    dlat = lat2 - lat1
    dlon = math.radians(b.lon - a.lon)
    hav = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    argument = min(1.0, math.sqrt(max(0.0, hav)))
    return 2 * EARTH_RADIUS_KM * math.asin(argument)
