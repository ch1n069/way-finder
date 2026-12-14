from dataclasses import dataclass
from enum import IntEnum

from planner.domain.geo import LatLon


class RiskLevel(IntEnum):
    """Weather risk at a point, ordered so that comparisons and max() mean "worse"."""

    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4

    @property
    def label(self) -> str:
        return self.name.replace("_", " ").title()


@dataclass(frozen=True, slots=True)
class Weather:
    """Hourly conditions at one place, in the units the risk rules are written in."""

    wind_mph: float
    rain_in_hr: float
    snow_in_hr: float


@dataclass(frozen=True, slots=True)
class Route:
    """One driving route, as the routing service planned it."""

    points: list[LatLon]  # the road shape, origin to destination
    elapsed_s: list[float]  # driving time from the origin to each point
    length_miles: float
    duration_s: float


@dataclass(frozen=True, slots=True)
class Place:
    """A place the user can pick as origin or destination."""

    label: str  # e.g. "Paris, Texas, United States"
    lat: float
    lon: float
