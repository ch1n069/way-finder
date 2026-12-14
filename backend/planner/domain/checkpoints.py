"""Checkpoints along a route: where and when the truck's weather is sampled.

A checkpoint is placed every `interval_miles` from the origin, plus one at the destination. Each one
covers the stretch of road centred on it (half the gap to each neighbour), so the covered miles add up
to the route length and become the "Severe miles" / "High miles" the ranking compares.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import pairwise

from planner.domain.geo import LatLon, cumulative_miles, point_at, segment_at

# An interval checkpoint this close to the destination would duplicate it, so it is dropped.
MIN_GAP_TO_DESTINATION_MILES = 0.1


@dataclass(frozen=True, slots=True)
class Checkpoint:
    mile: float
    lat: float
    lon: float
    eta: datetime
    covers_miles: float


def place_checkpoints(
    points: Sequence[LatLon],
    elapsed_s: Sequence[float],
    departure: datetime,
    interval_miles: float,
) -> list[Checkpoint]:
    """Checkpoints every `interval_miles` plus the destination.

    `elapsed_s[i]` is the driving time from the origin to `points[i]`; ETAs are interpolated from it.
    """
    _validate(points, elapsed_s, departure, interval_miles)
    cumulative = cumulative_miles(points)
    total = cumulative[-1]
    if total <= 0:
        raise ValueError("route has no length")

    miles = _checkpoint_miles(total, interval_miles)
    bounds = [0.0, *((a + b) / 2 for a, b in pairwise(miles)), total]

    checkpoints = []
    for mile, (start, end) in zip(miles, pairwise(bounds), strict=True):
        lat, lon = point_at(points, cumulative, mile)
        i, fraction = segment_at(cumulative, mile)
        elapsed = elapsed_s[i] + (elapsed_s[i + 1] - elapsed_s[i]) * fraction
        checkpoints.append(
            Checkpoint(
                mile=mile,
                lat=lat,
                lon=lon,
                eta=departure + timedelta(seconds=elapsed),
                covers_miles=end - start,
            )
        )
    return checkpoints


def _checkpoint_miles(total: float, interval: float) -> list[float]:
    miles = []
    mile = 0.0
    while mile < total - MIN_GAP_TO_DESTINATION_MILES:
        miles.append(mile)
        mile = len(miles) * interval  # multiply, not add, so float error does not build up
    return [*miles, total]


def _validate(
    points: Sequence[LatLon],
    elapsed_s: Sequence[float],
    departure: datetime,
    interval_miles: float,
) -> None:
    if interval_miles <= 0:
        raise ValueError("interval must be positive")
    if len(points) < 2:
        raise ValueError("a route needs at least two points")
    if len(elapsed_s) != len(points):
        raise ValueError("need one elapsed time per point")
    if elapsed_s[0] < 0 or any(b < a for a, b in pairwise(elapsed_s)):
        raise ValueError("elapsed times must start at zero or later and never decrease")
    if departure.utcoffset() is None:
        raise ValueError("departure must include a timezone")
