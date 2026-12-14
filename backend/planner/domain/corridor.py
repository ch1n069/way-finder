"""The trip corridor: the grid cells the weather heatmap is drawn on.

The map is split into fixed squares of `cell_deg` degrees. A square belongs to the corridor when its
centre is within `buffer_miles` of any route. Fixed squares mean overlapping routes share cells exactly,
and the same trip always asks for weather at the same places, so cached forecasts are reused.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from math import ceil, cos, floor, pi, radians

from planner.domain.geo import (
    EARTH_RADIUS_MILES,
    LatLon,
    cumulative_miles,
    haversine_miles,
    point_at,
)

CELL_DEG = 0.5  # about 35 x 28 mi in the US: 171 cells for the 3 Denver -> Dallas routes
BUFFER_MILES = 45
# Routes are checked every few miles; well under half a cell, so no cell along the way is skipped.
SAMPLE_STEP_MILES = 5
MILES_PER_DEGREE_LAT = EARTH_RADIUS_MILES * pi / 180

CellKey = tuple[int, int]  # (row, col) = (floor(lat / cell_deg), floor(lon / cell_deg))


@dataclass(frozen=True, slots=True)
class Cell:
    lat: float  # centre: where the weather is sampled
    lon: float
    south: float  # edges: the square drawn on the map
    west: float
    north: float
    east: float


def corridor_cells(
    routes: Sequence[Sequence[LatLon]],
    cell_deg: float = CELL_DEG,
    buffer_miles: float = BUFFER_MILES,
) -> list[Cell]:
    """Cells whose centre is within `buffer_miles` of any route, south-west first."""
    if not routes:
        raise ValueError("need at least one route")
    if cell_deg <= 0:
        raise ValueError("cell size must be positive")
    if buffer_miles < 0:
        raise ValueError("buffer must not be negative")

    keys: set[CellKey] = set()
    for points in routes:
        for lat, lon in _samples(points):
            _add_cells_near(lat, lon, cell_deg, buffer_miles, keys)
    return [_cell(key, cell_deg) for key in sorted(keys)]


def _samples(points: Sequence[LatLon]) -> list[LatLon]:
    cumulative = cumulative_miles(points)
    total = cumulative[-1]
    miles = [i * SAMPLE_STEP_MILES for i in range(ceil(total / SAMPLE_STEP_MILES))] + [total]
    return [point_at(points, cumulative, mile) for mile in miles]


def _add_cells_near(
    lat: float, lon: float, cell_deg: float, buffer_miles: float, keys: set[CellKey]
) -> None:
    row, col = floor(lat / cell_deg), floor(lon / cell_deg)
    # How many cells the buffer can reach; a degree of longitude shrinks towards the poles.
    # shortcut: no wrap at the 180th meridian, fine for North American routes.
    miles_per_cell_lat = cell_deg * MILES_PER_DEGREE_LAT
    miles_per_cell_lon = miles_per_cell_lat * max(cos(radians(lat)), 0.01)
    reach_rows = ceil(buffer_miles / miles_per_cell_lat) + 1
    reach_cols = ceil(buffer_miles / miles_per_cell_lon) + 1
    for r in range(row - reach_rows, row + reach_rows + 1):
        for c in range(col - reach_cols, col + reach_cols + 1):
            if (r, c) not in keys and haversine_miles(
                (lat, lon), _centre((r, c), cell_deg)
            ) <= buffer_miles:
                keys.add((r, c))


def _centre(key: CellKey, cell_deg: float) -> LatLon:
    row, col = key
    return (row + 0.5) * cell_deg, (col + 0.5) * cell_deg


def _cell(key: CellKey, cell_deg: float) -> Cell:
    row, col = key
    lat, lon = _centre(key, cell_deg)
    return Cell(
        lat=lat,
        lon=lon,
        south=row * cell_deg,
        west=col * cell_deg,
        north=(row + 1) * cell_deg,
        east=(col + 1) * cell_deg,
    )
