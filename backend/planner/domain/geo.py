"""Geometry along a route shape: decoding, distances and positions by mile."""

from bisect import bisect_right
from collections.abc import Sequence
from itertools import accumulate, pairwise
from math import asin, cos, radians, sin, sqrt

LatLon = tuple[float, float]

# Valhalla's radius (6,378,160 m, equatorial), so our distances match the route lengths it reports.
# The mean radius (6,371 km) comes out 0.11% shorter on every route.
EARTH_RADIUS_MILES = 6_378_160 / 1609.344


def haversine_miles(a: LatLon, b: LatLon) -> float:
    """Great-circle distance between two (lat, lon) points in degrees."""
    lat1, lon1, lat2, lon2 = map(radians, (*a, *b))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * asin(sqrt(h))


def decode_polyline(encoded: str, precision: int = 6) -> list[LatLon]:
    """Decode an encoded polyline (Google's format; Valhalla uses precision 6)."""
    factor = 10**precision
    points: list[LatLon] = []
    index = lat = lon = 0
    while index < len(encoded):
        deltas = []
        for _ in range(2):
            result = shift = 0
            while True:
                byte = ord(encoded[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            # The lowest bit is the sign: negative values are stored bit-inverted.
            deltas.append(~(result >> 1) if result & 1 else result >> 1)
        lat += deltas[0]
        lon += deltas[1]
        points.append((lat / factor, lon / factor))
    return points


def cumulative_miles(points: Sequence[LatLon]) -> list[float]:
    """Distance from the first point to each point: [0, d1, d1 + d2, ...]."""
    return list(accumulate((haversine_miles(a, b) for a, b in pairwise(points)), initial=0.0))


def segment_at(cumulative: Sequence[float], mile: float) -> tuple[int, float]:
    """The segment containing `mile` and how far along it is (0 to 1).

    Returns (i, fraction) for the segment from point i to point i + 1. Used to interpolate anything
    recorded per point, such as position or elapsed time.
    """
    if len(cumulative) < 2:
        raise ValueError("a route needs at least two points")
    if not 0 <= mile <= cumulative[-1]:
        raise ValueError(f"mile {mile} is outside the route (0 to {cumulative[-1]})")
    i = min(bisect_right(cumulative, mile), len(cumulative) - 1) - 1
    length = cumulative[i + 1] - cumulative[i]
    return i, (mile - cumulative[i]) / length if length else 0.0


def point_at(points: Sequence[LatLon], cumulative: Sequence[float], mile: float) -> LatLon:
    """The position `mile` miles along the route, interpolated between shape points."""
    i, fraction = segment_at(cumulative, mile)
    (lat1, lon1), (lat2, lon2) = points[i], points[i + 1]
    return lat1 + (lat2 - lat1) * fraction, lon1 + (lon2 - lon1) * fraction


def thin_points(points: Sequence[LatLon], min_gap_miles: float) -> list[LatLon]:
    """The points at least `min_gap_miles` from the previous kept one, plus both ends.

    For drawing: a route's line looks the same on a map with far fewer points.
    """
    if len(points) < 2:
        return list(points)
    kept = [points[0]]
    for point in points[1:-1]:
        if haversine_miles(kept[-1], point) >= min_gap_miles:
            kept.append(point)
    kept.append(points[-1])
    return kept
