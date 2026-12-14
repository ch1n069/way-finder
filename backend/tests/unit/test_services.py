from datetime import UTC, datetime, timedelta
from math import floor

import pytest

from planner.clients.http import UpstreamError
from planner.clients.valhalla import parse_routes
from planner.domain.corridor import corridor_cells
from planner.domain.geo import cumulative_miles
from planner.domain.models import RiskLevel, Route, Weather
from planner.services import FETCH_HOURS, HEATMAP_HOURS, TripRequest, plan_trip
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


def plan(
    *routes, conditions=lambda point, hour: CALM, load_lb=20_000, interval=25, departure=DEPARTURE
):
    weather = FakeWeather(conditions)
    trip = TripRequest(ORIGIN, DESTINATION, departure, load_lb, interval)
    return plan_trip(trip, FakeRouting(*routes), weather), weather


def wind(mph):
    return Weather(wind_mph=mph, rain_in_hr=0, snow_in_hr=0)


def rain(inches):
    return Weather(wind_mph=5, rain_in_hr=inches, snow_in_hr=0)


def stamped(point, hour):
    """Every value is the hour's index, so the result shows which hour each one came from."""
    return Weather(wind_mph=hour, rain_in_hr=hour, snow_in_hr=hour)


class TestWeatherRequest:
    def test_one_request_covers_every_checkpoint_and_corridor_cell(self):
        result, weather = plan(STRAIGHT, DOGLEG)

        (request,) = weather.requests
        checkpoints = sum(len(r.checkpoints) for r in result.routes)
        assert len(request["points"]) == checkpoints + len(result.heatmap)

    def test_starts_at_the_departure_hour_and_covers_rain_during_hour_48(self):
        result, weather = plan(STRAIGHT)

        assert weather.requests[0]["start"] == START
        # Rain during hour 48 is stamped hour 49, so 50 hours are fetched for a 49-hour slider.
        assert (HEATMAP_HOURS, FETCH_HOURS) == (49, 50)
        assert weather.requests[0]["hours"] == FETCH_HOURS
        assert result.heatmap_start == START


class TestCheckpoints:
    def test_wind_from_the_nearest_hour_rain_and_snow_from_the_hour_they_fall_in(self):
        result, _ = plan(STRAIGHT, conditions=stamped)

        for rated in result.routes[0].checkpoints:
            hours_after_start = (rated.checkpoint.eta - START) / timedelta(hours=1)
            assert rated.weather.wind_mph == round(hours_after_start)
            assert rated.weather.rain_in_hr == floor(hours_after_start) + 1
            assert rated.weather.snow_in_hr == floor(hours_after_start) + 1
        # Departure 14:45: wind nearest 15:00 (hour 1); rain 14:00-15:00, stamped 15:00 (hour 1).
        # Arrival ~18:17: wind nearest 18:00 (hour 4); rain 18:00-19:00, stamped 19:00 (hour 5).
        first, last = result.routes[0].checkpoints[0], result.routes[0].checkpoints[-1]
        assert (first.weather.wind_mph, first.weather.rain_in_hr) == (1, 1)
        assert (last.weather.wind_mph, last.weather.rain_in_hr) == (4, 5)

    def test_a_storm_in_the_hour_the_truck_passes_is_seen(self):
        # 0.6 in of rain from 14:00 to 15:00 (stamped 15:00); the truck sets off at 14:20.
        def storm(point, hour):
            return rain(0.6) if hour == 1 else CALM

        result, _ = plan(STRAIGHT, conditions=storm, departure=START + timedelta(minutes=20))

        assert result.routes[0].checkpoints[0].risk == RiskLevel.SEVERE

    @pytest.mark.parametrize(
        ("load_lb", "level"), [(30_000, RiskLevel.HIGH), (45_000, RiskLevel.SEVERE)]
    )
    def test_risk_follows_the_load_rules(self, load_lb, level):
        result, _ = plan(STRAIGHT, conditions=lambda point, hour: wind(40), load_lb=load_lb)

        assert {r.risk for r in result.routes[0].checkpoints} == {level}
        assert {risk for cell in result.heatmap for risk in cell.risk} == {level}

    def test_checkpoints_past_the_forecast_have_no_data(self):
        slow = route(ORIGIN, DESTINATION, mph=3)  # ~70 hours

        result, _ = plan(slow)

        etas = [
            (r.checkpoint.eta - START) / timedelta(hours=1) for r in result.routes[0].checkpoints
        ]
        risks = [r.risk for r in result.routes[0].checkpoints]
        # The rain for an ETA in hour 49 would be stamped hour 50, which is not fetched.
        assert risks == [None if h >= 49 else RiskLevel.LOW for h in etas]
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

    def test_each_slider_hour_has_its_wind_and_the_rain_falling_during_it(self):
        result, _ = plan(STRAIGHT, conditions=lambda point, hour: rain(0.6) if hour == 11 else CALM)

        # Rain stamped hour 11 fell during hour 10.
        for cell in result.heatmap:
            assert cell.risk[10] == RiskLevel.SEVERE
            assert set(cell.risk[:10] + cell.risk[11:]) == {RiskLevel.LOW}

    def test_missing_forecasts_stay_none_in_the_heatmap(self):
        result, _ = plan(STRAIGHT, conditions=lambda point, hour: None if hour == 3 else CALM)

        # A missing hour 3 lacks wind for slider hour 3 and rain for slider hour 2.
        for cell in result.heatmap:
            assert cell.risk[2] is None and cell.risk[3] is None
            assert cell.risk[4] == RiskLevel.LOW


def test_real_denver_dallas_routes_in_calm_weather_recommend_the_fastest():
    routes = parse_routes(VALHALLA_DENVER_DALLAS_RESPONSE)

    result, _ = plan(*routes)

    assert [r.id for r in result.routes] == ["A", "B", "C"]
    fastest = min(result.routes, key=lambda r: r.duration_s)
    assert result.ranking.recommendation.route_id == fastest.id
    assert result.ranking.recommendation.reason.startswith("Shorter travel time")
    for planned in result.routes:
        assert planned.assessment.total_miles == pytest.approx(planned.length_miles, rel=0.001)
