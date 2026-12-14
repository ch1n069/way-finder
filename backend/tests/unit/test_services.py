from datetime import UTC, datetime, timedelta

import pytest

from planner.clients.http import UpstreamError
from planner.clients.valhalla import parse_routes
from planner.domain.corridor import corridor_cells
from planner.domain.geo import cumulative_miles
from planner.domain.models import RiskLevel, Route, Weather
from planner.services import HEATMAP_HOURS, TripRequest, plan_trip
from tests.fixtures import VALHALLA_DENVER_DALLAS_RESPONSE

DEPARTURE = datetime(2026, 12, 15, 14, 45, tzinfo=UTC)
START = datetime(2026, 12, 15, 14, 0, tzinfo=UTC)  # the departure hour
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


def plan(*routes, conditions=lambda point, hour: CALM, load_lb=20_000, interval=25):
    weather = FakeWeather(conditions)
    trip = TripRequest(ORIGIN, DESTINATION, DEPARTURE, load_lb, interval)
    return plan_trip(trip, FakeRouting(*routes), weather), weather


def wind(mph):
    return Weather(wind_mph=mph, rain_in_hr=0, snow_in_hr=0)


class TestWeatherRequest:
    def test_one_request_covers_every_checkpoint_and_corridor_cell(self):
        result, weather = plan(STRAIGHT, DOGLEG)

        (request,) = weather.requests
        checkpoints = sum(len(r.checkpoints) for r in result.routes)
        assert len(request["points"]) == checkpoints + len(result.heatmap)

    def test_starts_at_the_departure_hour_and_covers_48_hours_after_it(self):
        result, weather = plan(STRAIGHT)

        assert weather.requests[0]["start"] == START
        assert weather.requests[0]["hours"] == HEATMAP_HOURS == 49
        assert result.heatmap_start == START


class TestCheckpoints:
    def test_each_checkpoint_gets_the_forecast_for_the_hour_nearest_its_eta(self):
        # The wind speed is the hour number, so it shows which hour was picked.
        result, _ = plan(STRAIGHT, conditions=lambda point, hour: wind(hour))

        for rated in result.routes[0].checkpoints:
            hours_after_start = (rated.checkpoint.eta - START) / timedelta(hours=1)
            assert rated.weather.wind_mph == round(hours_after_start)
        # Departure 14:45 is nearest 15:00 (hour 1); arrival ~3.5 h later, 18:17, is nearest 18:00.
        assert result.routes[0].checkpoints[0].weather.wind_mph == 1
        assert result.routes[0].checkpoints[-1].weather.wind_mph == 4

    @pytest.mark.parametrize(
        ("load_lb", "level"), [(30_000, RiskLevel.HIGH), (45_000, RiskLevel.SEVERE)]
    )
    def test_risk_follows_the_load_rules(self, load_lb, level):
        result, _ = plan(STRAIGHT, conditions=lambda point, hour: wind(40), load_lb=load_lb)

        assert {r.risk for r in result.routes[0].checkpoints} == {level}
        assert {risk for cell in result.heatmap for risk in cell.risk} == {level}

    def test_checkpoints_past_hour_48_have_no_data(self):
        slow = route(ORIGIN, DESTINATION, mph=3)  # ~70 hours

        result, _ = plan(slow)

        etas = [
            (r.checkpoint.eta - START) / timedelta(hours=1) for r in result.routes[0].checkpoints
        ]
        risks = [r.risk for r in result.routes[0].checkpoints]
        assert risks == [None if round(h) > 48 else RiskLevel.LOW for h in etas]
        assert None in risks


class TestRoutes:
    def test_routes_are_named_in_the_routing_services_order(self):
        result, _ = plan(STRAIGHT, DOGLEG)

        assert [r.id for r in result.routes] == ["A", "B"]

    def test_miles_by_level_add_up_to_the_route_length(self):
        result, _ = plan(
            STRAIGHT, conditions=lambda point, hour: wind(30 if point[1] > -103 else 5)
        )

        assessment = result.routes[0].assessment
        assert sum(assessment.miles_by_level.values()) == pytest.approx(STRAIGHT.length_miles)
        assert assessment.miles_by_level[RiskLevel.MODERATE] == pytest.approx(
            STRAIGHT.length_miles / 2, abs=25
        )

    def test_drawn_path_is_thinned_but_keeps_both_ends(self):
        real = parse_routes(VALHALLA_DENVER_DALLAS_RESPONSE)[0]

        result, _ = plan(real)

        path = result.routes[0].path
        assert len(path) < len(real.points) / 2
        assert (path[0], path[-1]) == (real.points[0], real.points[-1])

    def test_recommends_the_route_that_avoids_severe_weather_even_if_slower(self):
        def severe_north(point, hour):
            return wind(50) if point[0] > 39.5 else CALM

        result, _ = plan(STRAIGHT, DOGLEG, conditions=severe_north)

        assert DOGLEG.duration_s > STRAIGHT.duration_s
        assert result.ranking.recommendation.route_id == "B"
        assert result.ranking.recommendation.reason.startswith("Fewer Severe miles than Route A")


class TestMissingWeather:
    def test_missing_forecasts_are_no_data_miles_not_low_risk(self):
        result, _ = plan(STRAIGHT, conditions=lambda point, hour: None if point[1] > -103 else CALM)

        planned = result.routes[0]
        assert planned.no_data_miles == pytest.approx(STRAIGHT.length_miles / 2, abs=25)
        assert sum(planned.assessment.miles_by_level.values()) == pytest.approx(
            STRAIGHT.length_miles - planned.no_data_miles
        )
        assert any(r.risk is None and r.weather is None for r in planned.checkpoints)
        assert result.warnings == [
            f"No weather data for {planned.no_data_miles:,.0f} mi of Route A; "
            "its risk there is unknown."
        ]

    def test_no_warnings_when_every_checkpoint_has_data(self):
        result, _ = plan(STRAIGHT)

        assert result.warnings == []

    def test_no_weather_anywhere_on_a_route_is_an_upstream_error(self):
        with pytest.raises(UpstreamError, match="Route A"):
            plan(STRAIGHT, conditions=lambda point, hour: None)


class TestHeatmap:
    def test_every_corridor_cell_gets_49_hourly_risks(self):
        # Severe wind everywhere at hour 10 only.
        result, _ = plan(
            STRAIGHT, DOGLEG, conditions=lambda point, hour: wind(50 if hour == 10 else 5)
        )

        assert [h.cell for h in result.heatmap] == corridor_cells([STRAIGHT.points, DOGLEG.points])
        for cell in result.heatmap:
            assert len(cell.risk) == 49
            assert cell.risk[10] == RiskLevel.SEVERE
            assert set(cell.risk[:10] + cell.risk[11:]) == {RiskLevel.LOW}

    def test_missing_forecasts_stay_none_in_the_heatmap(self):
        result, _ = plan(STRAIGHT, conditions=lambda point, hour: None if hour == 3 else CALM)

        assert all(cell.risk[3] is None for cell in result.heatmap)


def test_real_denver_dallas_routes_in_calm_weather_recommend_the_fastest():
    routes = parse_routes(VALHALLA_DENVER_DALLAS_RESPONSE)

    result, _ = plan(*routes)

    assert [r.id for r in result.routes] == ["A", "B", "C"]
    fastest = min(result.routes, key=lambda r: r.duration_s)
    assert result.ranking.recommendation.route_id == fastest.id
    assert result.ranking.recommendation.reason.startswith("Shorter travel time")
    for planned in result.routes:
        assert planned.assessment.total_miles == pytest.approx(planned.length_miles, rel=0.001)
