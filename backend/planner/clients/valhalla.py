"""Truck routes from Valhalla (https://valhalla.github.io/valhalla/api/turn-by-turn/api-reference/).

Valhalla is asked for up to 2 alternates besides the main route. When it returns fewer than 3 routes in
total, it is asked again through a detour point on each side of the trip, and any route that is really
different from the ones we have is added.
"""

from collections.abc import Sequence
from math import cos, radians
from typing import Any

from django.conf import settings
from django.core.cache import cache

import requests

from planner.clients.http import NoRouteFound, UpstreamError, post_json
from planner.domain.geo import LatLon, cumulative_miles, decode_polyline
from planner.domain.models import Route

SERVICE = "Valhalla"
ROUTE_COUNT = 3
LB_PER_METRIC_TON = 2204.62
CACHE_SECONDS = 60 * 60

# Detour points sit beside the trip's midpoint, this fraction of the trip's length away.
DETOUR_OFFSET = 0.15
# A detour route is dropped if it shares this much road with a route we already have...
MAX_SHARED_ROAD = 0.8
# ...or is this much longer than the shortest route.
MAX_LENGTH_RATIO = 1.5

# Valhalla error codes that mean "this trip cannot be routed", with what to tell the user.
NO_ROUTE_ERRORS = {
    154: "The trip is too long for the routing service (about 930 miles in a straight line at most).",
    171: "No road found near the origin or destination.",
    442: "No road route connects the origin and destination.",
}


class ValhallaClient:
    def __init__(self, session: requests.Session, base_url: str | None = None):
        self._session = session
        self._url = (base_url or settings.VALHALLA_URL).rstrip("/") + "/route"

    def fetch_routes(self, origin: LatLon, destination: LatLon, load_lb: float) -> list[Route]:
        """Up to 3 distinct truck routes, the service's preferred one first. Cached for an hour."""
        key = "valhalla:{:.4f},{:.4f}:{:.4f},{:.4f}:{:.0f}".format(*origin, *destination, load_lb)
        routes = cache.get(key)
        if routes is None:
            routes = self._fetch(origin, destination, load_lb)
            cache.set(key, routes, CACHE_SECONDS)
        return routes

    def _fetch(self, origin: LatLon, destination: LatLon, load_lb: float) -> list[Route]:
        routes = self._request([origin, destination], load_lb, alternates=ROUTE_COUNT - 1)
        for via in detour_points(origin, destination):
            if len(routes) >= ROUTE_COUNT:
                break
            try:
                detour = self._request([origin, via, destination], load_lb, alternates=0)[0]
            except NoRouteFound:
                continue  # e.g. the detour point is off-road or makes the trip too long
            if is_distinct(detour, routes):
                routes.append(detour)
        return routes[:ROUTE_COUNT]

    def _request(self, locations: Sequence[LatLon], load_lb: float, alternates: int) -> list[Route]:
        payload = {
            # "through" keeps a detour point from splitting the trip into separate legs.
            "locations": [
                {
                    "lat": lat,
                    "lon": lon,
                    "type": "break" if i in (0, len(locations) - 1) else "through",
                }
                for i, (lat, lon) in enumerate(locations)
            ],
            "costing": "truck",
            "costing_options": {"truck": {"weight": round(load_lb / LB_PER_METRIC_TON, 2)}},
            "alternates": alternates,
            "units": "miles",
        }
        try:
            body = post_json(self._session, SERVICE, self._url, payload)
        except UpstreamError as error:
            code = error.body.get("error_code") if isinstance(error.body, dict) else None
            if code in NO_ROUTE_ERRORS:
                raise NoRouteFound(NO_ROUTE_ERRORS[code]) from error
            raise
        return parse_routes(body)


def parse_routes(body: dict[str, Any]) -> list[Route]:
    """The main trip and its alternates, as domain routes."""
    try:
        trips = [body["trip"], *(alternate["trip"] for alternate in body.get("alternates", []))]
        return [_parse_trip(trip) for trip in trips]
    except (KeyError, TypeError, IndexError, ValueError) as error:
        raise UpstreamError(SERVICE, f"unexpected response: {error!r}") from error


def _parse_trip(trip: dict[str, Any]) -> Route:
    (leg,) = trip["legs"]  # every request is one leg: detour points are "through" locations
    points = decode_polyline(leg["shape"])
    return Route(
        points=points,
        elapsed_s=elapsed_per_point(points, leg["maneuvers"]),
        length_miles=trip["summary"]["length"],
        duration_s=trip["summary"]["time"],
    )


def elapsed_per_point(points: Sequence[LatLon], maneuvers: Sequence[dict[str, Any]]) -> list[float]:
    """Driving time to each shape point: each maneuver's time spread over its points by distance."""
    miles = cumulative_miles(points)
    elapsed = [0.0] * len(points)
    start_s = 0.0
    for maneuver in maneuvers:
        begin, end = maneuver["begin_shape_index"], maneuver["end_shape_index"]
        span = miles[end] - miles[begin]
        for i in range(begin + 1, end + 1):
            share = (miles[i] - miles[begin]) / span if span else 1.0
            elapsed[i] = start_s + maneuver["time"] * share
        start_s += maneuver["time"]
    return elapsed


def detour_points(origin: LatLon, destination: LatLon) -> list[LatLon]:
    """One point on each side of the trip's midpoint, DETOUR_OFFSET of the trip length away."""
    (lat1, lon1), (lat2, lon2) = origin, destination
    mid_lat, mid_lon = (lat1 + lat2) / 2, (lon1 + lon2) / 2
    lon_scale = cos(radians(mid_lat))  # a degree of longitude is shorter away from the equator
    north, east = lat2 - lat1, (lon2 - lon1) * lon_scale
    # Rotating (north, east) by 90° gives the sideways direction; its length is the trip's length.
    side_north, side_east = -east * DETOUR_OFFSET, north * DETOUR_OFFSET
    return [
        (mid_lat + sign * side_north, mid_lon + sign * side_east / lon_scale) for sign in (1, -1)
    ]


def is_distinct(candidate: Route, routes: Sequence[Route]) -> bool:
    """Not mostly the same road as an existing route, and not an absurdly long way round."""
    shortest = min(route.length_miles for route in routes)
    if candidate.length_miles > shortest * MAX_LENGTH_RATIO:
        return False
    return all(shared_road(candidate, route) < MAX_SHARED_ROAD for route in routes)


def shared_road(a: Route, b: Route) -> float:
    """Share of route a's shape points that route b also passes through (to about 10 m)."""
    a_points = _rounded_points(a)
    return len(a_points & _rounded_points(b)) / len(a_points)


def _rounded_points(route: Route) -> set[LatLon]:
    return {(round(lat, 4), round(lon, 4)) for lat, lon in route.points}
