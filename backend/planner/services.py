"""Planning a trip: routes, weather at each checkpoint's ETA, risk, the recommendation and the heatmap.

`plan_trip` only joins the domain functions and the upstream clients; each step lives where it is tested.
Weather for the checkpoints and the heatmap comes from one batched fetch of hourly forecasts from the
departure hour, which covers both the checkpoint ETAs and the 0–48 h slider.

Open-Meteo stamps each hour with a time: wind is the value at that time, but rain and snowfall are the
total for the hour *before* it ("15:00 rain" fell from 14:00 to 15:00). So the weather at a moment takes
wind from the nearest hour and rain and snow from the hour that ends next.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from math import floor
from string import ascii_uppercase
from typing import Protocol

from planner.clients.http import UpstreamError
from planner.domain.checkpoints import Checkpoint, place_checkpoints
from planner.domain.corridor import Cell, corridor_cells
from planner.domain.geo import LatLon, thin_points
from planner.domain.models import RiskLevel, Route, Weather
from planner.domain.ranking import Ranking, RiskSegment, RouteAssessment, assess, rank
from planner.domain.risk import classify

HEATMAP_HOURS = 49  # hour 0 (departure) to hour 48
FETCH_HOURS = HEATMAP_HOURS + 1  # rain during hour 48 is stamped hour 49
DRAWN_POINT_GAP_MILES = (
    0.1  # route lines sent for drawing: about 4,000 points per 800 mi instead of 10,000
)

Series = Sequence[Weather | None]


class RouteProvider(Protocol):
    def fetch_routes(self, origin: LatLon, destination: LatLon, load_lb: float) -> list[Route]:
        """Up to 3 routes, the preferred one first (`ValhallaClient`)."""


class WeatherProvider(Protocol):
    def hourly_weather(
        self, points: Sequence[LatLon], start: datetime, hours: int
    ) -> Sequence[Series]:
        """`hours` hourly forecasts per point from `start`, in the points' order (`OpenMeteoClient`)."""


@dataclass(frozen=True, slots=True)
class TripRequest:
    origin: LatLon
    destination: LatLon
    departure: datetime  # must include a timezone
    load_lb: float
    interval_miles: float


@dataclass(frozen=True, slots=True)
class CheckpointRisk:
    checkpoint: Checkpoint
    weather: Weather | None  # None: no forecast for this place and hour
    risk: RiskLevel | None


@dataclass(frozen=True, slots=True)
class PlannedRoute:
    id: str
    path: list[LatLon]  # thinned, for drawing
    length_miles: float
    duration_s: float
    checkpoints: list[CheckpointRisk]
    assessment: RouteAssessment  # over the miles that have weather data
    no_data_miles: float


@dataclass(frozen=True, slots=True)
class HeatCell:
    cell: Cell
    risk: list[RiskLevel | None]  # one per hour from the heatmap start


@dataclass(frozen=True, slots=True)
class TripPlan:
    routes: list[PlannedRoute]  # in the routing service's order: A, B, C
    ranking: Ranking
    heatmap_start: datetime  # hour 0 of every cell's risk list: the departure hour, in UTC
    heatmap: list[HeatCell]
    warnings: list[str]


def plan_trip(trip: TripRequest, routing: RouteProvider, weather: WeatherProvider) -> TripPlan:
    routes = routing.fetch_routes(trip.origin, trip.destination, trip.load_lb)
    checkpoints = [
        place_checkpoints(route.points, route.elapsed_s, trip.departure, trip.interval_miles)
        for route in routes
    ]
    cells = corridor_cells([route.points for route in routes])

    start = trip.departure.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    points = [(c.lat, c.lon) for route_checkpoints in checkpoints for c in route_checkpoints]
    points += [(cell.lat, cell.lon) for cell in cells]
    series = iter(weather.hourly_weather(points, start, FETCH_HOURS))

    planned = []
    for index, (route, route_checkpoints) in enumerate(zip(routes, checkpoints, strict=True)):
        rated = []
        for checkpoint in route_checkpoints:
            conditions = _at_eta(next(series), start, checkpoint.eta)
            risk = None if conditions is None else classify(conditions, trip.load_lb)
            rated.append(CheckpointRisk(checkpoint, conditions, risk))
        planned.append(_planned_route(ascii_uppercase[index], route, rated))

    heatmap = []
    for cell in cells:
        forecasts = next(series)
        hourly = (_conditions(forecasts, hour, hour + 1) for hour in range(HEATMAP_HOURS))
        heatmap.append(
            HeatCell(cell, [None if w is None else classify(w, trip.load_lb) for w in hourly])
        )
    return TripPlan(
        routes=planned,
        ranking=rank([route.assessment for route in planned]),
        heatmap_start=start,
        heatmap=heatmap,
        warnings=[
            f"No weather data for {route.no_data_miles:,.0f} mi of Route {route.id}; "
            "its risk there is unknown."
            for route in planned
            if route.no_data_miles > 0
        ],
    )


def _at_eta(series: Series, start: datetime, eta: datetime) -> Weather | None:
    """The weather at `eta`: wind from the nearest hour, rain and snow from the hour it falls in."""
    hours = (eta - start) / timedelta(hours=1)
    return _conditions(series, round(hours), floor(hours) + 1)


def _conditions(series: Series, wind_hour: int, precipitation_hour: int) -> Weather | None:
    """Wind stamped `wind_hour` with the rain and snow stamped `precipitation_hour`.

    None if either hour was not fetched or has no forecast.
    """
    if not (0 <= wind_hour < len(series) and 0 <= precipitation_hour < len(series)):
        return None
    wind, precipitation = series[wind_hour], series[precipitation_hour]
    if wind is None or precipitation is None:
        return None
    return Weather(wind.wind_mph, precipitation.rain_in_hr, precipitation.snow_in_hr)


def _planned_route(route_id: str, route: Route, rated: list[CheckpointRisk]) -> PlannedRoute:
    segments = [RiskSegment(r.checkpoint.covers_miles, r.risk) for r in rated if r.risk is not None]
    if not segments:
        raise UpstreamError("Open-Meteo", f"no weather data anywhere along Route {route_id}")
    return PlannedRoute(
        id=route_id,
        path=thin_points(route.points, DRAWN_POINT_GAP_MILES),
        length_miles=route.length_miles,
        duration_s=route.duration_s,
        checkpoints=rated,
        assessment=assess(route_id, segments, route.duration_s),
        no_data_miles=sum(r.checkpoint.covers_miles for r in rated if r.risk is None),
    )
