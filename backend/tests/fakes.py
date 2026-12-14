"""Fake upstream providers and simple routes, so service and API tests need no network."""

from planner.domain.geo import cumulative_miles
from planner.domain.models import Route, Weather

ORIGIN, DESTINATION = (40.0, -105.0), (40.0, -101.0)
CALM = Weather(wind_mph=5, rain_in_hr=0, snow_in_hr=0)


def route(*corners, mph=60.0):
    """A route through `corners`, with a shape point about every mile, driven at a steady `mph`."""
    points = [corners[0]]
    for (lat1, lon1), (lat2, lon2) in zip(corners, corners[1:]):
        steps = 200
        points += [
            (lat1 + (lat2 - lat1) * i / steps, lon1 + (lon2 - lon1) * i / steps)
            for i in range(1, steps + 1)
        ]
    miles = cumulative_miles(points)
    elapsed = [m / mph * 3600 for m in miles]
    return Route(points=points, elapsed_s=elapsed, length_miles=miles[-1], duration_s=elapsed[-1])


STRAIGHT = route(ORIGIN, DESTINATION)  # ~212 mi along latitude 40
DOGLEG = route(ORIGIN, (38.0, -103.0), DESTINATION)  # longer, dips south to latitude 38


class FakeRouting:
    def __init__(self, *routes):
        self.routes = list(routes)

    def fetch_routes(self, origin, destination, load_lb):
        return self.routes


class FakeWeather:
    """Weather from `conditions(point, hour)`; records every request."""

    def __init__(self, conditions=lambda point, hour: CALM):
        self.conditions = conditions
        self.requests = []

    def hourly_weather(self, points, start, hours):
        self.requests.append({"points": list(points), "start": start, "hours": hours})
        return [[self.conditions(point, hour) for hour in range(hours)] for point in points]
