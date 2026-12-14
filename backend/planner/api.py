"""The HTTP boundary: checking what the browser sends and shaping what it gets back.

Everything from the request is untrusted; it becomes a `TripRequest` only once every field has been
checked. Risk levels go out as numbers 0–4 (Low to No Travel), with `risk_levels` naming them, so the
heatmap's 49 values per cell stay small.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from math import isfinite
from typing import Any

from planner.domain.geo import LatLon, haversine_miles
from planner.domain.models import Place, RiskLevel
from planner.services import HEATMAP_HOURS, PlannedRoute, TripPlan, TripRequest

INTERVALS_MILES = (10, 25, 50)
MAX_LOAD_LB = 200_000
MIN_TRIP_MILES = 1
DEPARTURE_GRACE = timedelta(hours=1)  # "leave now" still works after the form has sat open a while
DEPARTURE_HORIZON = timedelta(
    days=7
)  # plus 48 h of heatmap stays inside Open-Meteo's 16-day forecast
MAX_QUERY_LENGTH = 200
COORD_DECIMALS = 5  # about 1 m
MILES_DECIMALS = 1


class InvalidInput(Exception):
    """The request cannot be planned; `errors` maps each bad field to what is wrong with it."""

    def __init__(self, errors: dict[str, str]):
        super().__init__(errors)
        self.errors = errors


def parse_trip(body: Any, now: datetime) -> TripRequest:
    if not isinstance(body, dict):
        raise InvalidInput({"body": "Expected a JSON object."})
    errors: dict[str, str] = {}

    def field(name: str, parse: Callable[[Any], Any]) -> Any:
        try:
            return parse(body.get(name))
        except ValueError as error:
            errors[name] = str(error)
            return None

    origin = field("origin", _point)
    destination = field("destination", _point)
    departure = field("departure", lambda value: _departure(value, now))
    load_lb = field("load_lb", _load)
    interval = field("interval_miles", _interval)
    if origin and destination and haversine_miles(origin, destination) < MIN_TRIP_MILES:
        errors["destination"] = "Destination must be at least 1 mile from the origin."
    if errors:
        raise InvalidInput(errors)
    return TripRequest(origin, destination, departure, load_lb, interval)


def parse_query(query: str | None) -> str:
    if query is None:
        raise InvalidInput({"q": "Missing search text."})
    if len(query) > MAX_QUERY_LENGTH:
        raise InvalidInput({"q": f"Search text must be at most {MAX_QUERY_LENGTH} characters."})
    return query


def _number(value: Any) -> float:
    # bool is an int in Python; NaN and Infinity are accepted by the JSON parser.
    if isinstance(value, bool) or not isinstance(value, int | float) or not isfinite(value):
        raise ValueError("Must be a number.")
    return float(value)


def _point(value: Any) -> LatLon:
    if not isinstance(value, dict):
        raise ValueError("Must be an object with lat and lon.")
    lat, lon = _number(value.get("lat")), _number(value.get("lon"))
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("lat must be -90 to 90 and lon -180 to 180.")
    return lat, lon


def _departure(value: Any, now: datetime) -> datetime:
    if not isinstance(value, str):
        raise ValueError("Must be a date and time, like 2026-12-15T08:00:00-07:00.")
    departure = datetime.fromisoformat(value)  # its ValueError says what is wrong
    if departure.utcoffset() is None:
        raise ValueError("Must include a time zone offset, like -07:00 or Z.")
    if not now - DEPARTURE_GRACE <= departure <= now + DEPARTURE_HORIZON:
        raise ValueError("Must be between 1 hour ago and 7 days from now.")
    return departure


def _load(value: Any) -> float:
    load = _number(value)
    if not 0 <= load <= MAX_LOAD_LB:
        raise ValueError(f"Must be between 0 and {MAX_LOAD_LB:,} lb.")
    return load


def _interval(value: Any) -> float:
    if isinstance(value, bool) or value not in INTERVALS_MILES:
        raise ValueError("Must be 10, 25 or 50.")
    return float(value)


def trip_plan_json(plan: TripPlan) -> dict[str, Any]:
    recommendation = plan.ranking.recommendation
    return {
        "risk_levels": [level.label for level in RiskLevel],
        "routes": [_route_json(route) for route in plan.routes],
        "ranking": [assessment.route_id for assessment in plan.ranking.routes],
        "recommendation": {
            "route_id": recommendation.route_id,
            "reason": recommendation.reason,
            "warning": recommendation.warning,
        },
        "heatmap": {
            "start": plan.heatmap_start.isoformat(timespec="seconds"),
            "hours": HEATMAP_HOURS,
            "cells": [
                {
                    "south": h.cell.south,
                    "west": h.cell.west,
                    "north": h.cell.north,
                    "east": h.cell.east,
                    "risk": h.risk,
                }
                for h in plan.heatmap
            ],
        },
        "warnings": plan.warnings,
    }


def _route_json(route: PlannedRoute) -> dict[str, Any]:
    assessment = route.assessment
    return {
        "id": route.id,
        "length_miles": round(route.length_miles, MILES_DECIMALS),
        "duration_s": round(route.duration_s),
        "miles_by_level": [
            round(assessment.miles_by_level[level], MILES_DECIMALS) for level in RiskLevel
        ],
        "average_risk": round(assessment.average_risk, 3),
        "no_data_miles": round(route.no_data_miles, MILES_DECIMALS),
        "path": [
            [round(lat, COORD_DECIMALS), round(lon, COORD_DECIMALS)] for lat, lon in route.path
        ],
        "checkpoints": [
            {
                "mile": round(r.checkpoint.mile, MILES_DECIMALS),
                "lat": round(r.checkpoint.lat, COORD_DECIMALS),
                "lon": round(r.checkpoint.lon, COORD_DECIMALS),
                "eta": r.checkpoint.eta.astimezone(UTC).isoformat(timespec="seconds"),
                "covers_miles": round(r.checkpoint.covers_miles, MILES_DECIMALS),
                "weather": (
                    None
                    if r.weather is None
                    else {
                        "wind_mph": r.weather.wind_mph,
                        "rain_in_hr": r.weather.rain_in_hr,
                        "snow_in_hr": r.weather.snow_in_hr,
                    }
                ),
                "risk": r.risk,
            }
            for r in route.checkpoints
        ],
    }


def place_json(place: Place) -> dict[str, Any]:
    return {"label": place.label, "lat": place.lat, "lon": place.lon}
