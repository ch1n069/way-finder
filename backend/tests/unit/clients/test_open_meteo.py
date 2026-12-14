import copy
from datetime import UTC, datetime, timedelta, timezone

import pytest

from planner.clients.http import UpstreamError
from planner.clients.open_meteo import BATCH_SIZE, OpenMeteoClient, parse_forecasts
from planner.domain.models import Weather
from tests.conftest import StubSession, json_response
from tests.fixtures import OPEN_METEO_THREE_POINTS as RECORDED

START = datetime(2026, 12, 15, 14, 0, tzinfo=UTC)
HOURS = 49
DENVER, DODGE, DALLAS = (39.74, -104.99), (36.25, -100.5), (32.78, -96.8)


def forecast(count, wind=10.0, hours=HOURS, start=START):
    """A synthetic Open-Meteo answer for `count` locations with constant weather."""
    location = {
        "hourly": {
            "time": [(start + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(hours)],
            "wind_speed_10m": [wind] * hours,
            "rain": [0.0] * hours,
            "showers": [0.0] * hours,
            "snowfall": [0.0] * hours,
        }
    }
    return json_response([copy.deepcopy(location) for _ in range(count)])


def client(*responses):
    session = StubSession(*responses)
    return OpenMeteoClient(session, base_url="https://meteo.test"), session


class TestParse:
    def test_recorded_response_gives_one_series_per_point(self):
        series = parse_forecasts(RECORDED, 3, START, HOURS)

        assert [len(s) for s in series] == [HOURS, HOURS, HOURS]
        hourly = RECORDED[0]["hourly"]
        assert series[0][0] == Weather(
            wind_mph=hourly["wind_speed_10m"][0],
            rain_in_hr=hourly["rain"][0] + hourly["showers"][0],
            snow_in_hr=hourly["snowfall"][0],
        )

    def test_units_are_the_ones_the_risk_rules_use(self):
        assert RECORDED[0]["hourly_units"] == {
            "time": "iso8601",
            "wind_speed_10m": "mp/h",
            "rain": "inch",
            "showers": "inch",
            "snowfall": "inch",
        }

    def test_single_location_answer_is_an_object_not_a_list(self):
        series = parse_forecasts(RECORDED[0], 1, START, HOURS)

        assert len(series) == 1

    def test_thunderstorm_showers_count_as_rain(self):
        body = copy.deepcopy(RECORDED[:1])
        body[0]["hourly"]["rain"][3] = 0.0
        body[0]["hourly"]["showers"][3] = 0.6  # Severe on its own

        series = parse_forecasts(body, 1, START, HOURS)[0]

        assert series[3].rain_in_hr == pytest.approx(0.6)

    def test_missing_values_become_none(self):
        body = copy.deepcopy(RECORDED[:1])
        body[0]["hourly"]["snowfall"][5] = None

        series = parse_forecasts(body, 1, START, HOURS)[0]

        assert series[5] is None
        assert series[4] is not None

    @pytest.mark.parametrize(
        ("body", "count", "start", "hours"),
        [
            pytest.param(RECORDED, 2, START, HOURS, id="wrong-location-count"),
            pytest.param(RECORDED, 3, START, HOURS + 1, id="too-few-hours"),
            pytest.param(RECORDED, 3, START + timedelta(hours=1), HOURS, id="wrong-start-hour"),
            pytest.param([{"hourly": {}}], 1, START, HOURS, id="no-hourly-data"),
            pytest.param([{}], 1, START, HOURS, id="no-hourly-key"),
        ],
    )
    def test_unusable_answers_are_upstream_errors(self, body, count, start, hours):
        with pytest.raises(UpstreamError):
            parse_forecasts(body, count, start, hours)

    def test_columns_of_different_lengths_are_an_upstream_error(self):
        body = copy.deepcopy(RECORDED[:1])
        body[0]["hourly"]["rain"].pop()

        with pytest.raises(UpstreamError):
            parse_forecasts(body, 1, START, HOURS)


class TestRequest:
    def test_asks_for_the_risk_fields_in_risk_units_from_the_start_hour(self):
        meteo, session = client(json_response(RECORDED))

        meteo.hourly_weather([DENVER, DODGE, DALLAS], START, HOURS)

        (request,) = session.requests
        assert request["url"] == "https://meteo.test/v1/forecast"
        assert request["params"] == {
            "latitude": "39.74,36.25,32.78",
            "longitude": "-104.99,-100.50,-96.80",
            "hourly": "wind_speed_10m,rain,showers,snowfall",
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "timezone": "GMT",
            "start_hour": "2026-12-15T14:00",
            "end_hour": "2026-12-17T14:00",  # 49 hours: hour 0 to hour 48
        }

    def test_start_is_the_departure_hour_in_utc(self):
        meteo, session = client(json_response(RECORDED))
        departure = datetime(2026, 12, 15, 7, 45, tzinfo=timezone(timedelta(hours=-7)))  # 14:45 UTC

        meteo.hourly_weather([DENVER, DODGE, DALLAS], departure, HOURS)

        assert session.requests[0]["params"]["start_hour"] == "2026-12-15T14:00"

    def test_series_come_back_in_the_order_of_the_points(self):
        meteo, _ = client(json_response(RECORDED))

        series = meteo.hourly_weather([DENVER, DODGE, DALLAS], START, HOURS)

        assert series == parse_forecasts(RECORDED, 3, START, HOURS)

    def test_batches_of_at_most_100_points(self):
        points = [(30 + i * 0.01, -100.0) for i in range(230)]
        meteo, session = client(forecast(100), forecast(100), forecast(30))

        series = meteo.hourly_weather(points, START, HOURS)

        assert len(series) == 230
        sizes = [len(r["params"]["latitude"].split(",")) for r in session.requests]
        assert sizes == [BATCH_SIZE, BATCH_SIZE, 30]

    def test_repeated_points_are_fetched_once(self):
        meteo, session = client(forecast(1))

        series = meteo.hourly_weather([DENVER, DENVER, (39.7401, -104.9899)], START, HOURS)

        assert len(series) == 3
        assert session.requests[0]["params"]["latitude"] == "39.74"


class TestCache:
    def test_a_repeat_request_is_served_from_cache(self):
        meteo, session = client(
            json_response(RECORDED)
        )  # one response: a second request would fail

        first = meteo.hourly_weather([DENVER, DODGE, DALLAS], START, HOURS)
        second = meteo.hourly_weather([DENVER, DODGE, DALLAS], START, HOURS)

        assert first == second
        assert len(session.requests) == 1

    def test_only_points_not_yet_cached_are_fetched(self):
        meteo, session = client(forecast(2, wind=10), forecast(1, wind=40))

        meteo.hourly_weather([DENVER, DODGE], START, HOURS)
        series = meteo.hourly_weather([DODGE, DALLAS, DENVER], START, HOURS)

        assert session.requests[1]["params"]["latitude"] == "32.78"
        assert [s[0].wind_mph for s in series] == [10, 40, 10]

    def test_a_different_start_hour_is_a_new_request(self):
        later = START + timedelta(hours=1)
        meteo, session = client(forecast(1), forecast(1, start=later))

        meteo.hourly_weather([DENVER], START, HOURS)
        meteo.hourly_weather([DENVER], later, HOURS)

        assert len(session.requests) == 2

    def test_failures_are_not_cached(self):
        meteo, _ = client(json_response({"error": True, "reason": "busy"}, status=429), forecast(1))

        with pytest.raises(UpstreamError, match="busy"):
            meteo.hourly_weather([DENVER], START, HOURS)

        assert len(meteo.hourly_weather([DENVER], START, HOURS)) == 1


class TestValidation:
    def test_start_needs_a_timezone(self):
        meteo, _ = client()

        with pytest.raises(ValueError):
            meteo.hourly_weather([DENVER], datetime(2026, 12, 15, 14), HOURS)

    def test_needs_at_least_one_hour(self):
        meteo, _ = client()

        with pytest.raises(ValueError):
            meteo.hourly_weather([DENVER], START, 0)

    def test_no_points_makes_no_request(self):
        meteo, session = client()

        assert meteo.hourly_weather([], START, HOURS) == []
        assert session.requests == []
