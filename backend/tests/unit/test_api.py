import json
from datetime import UTC, datetime, timedelta, timezone

import pytest

from planner.api import InvalidInput, parse_query, parse_trip, trip_plan_json
from planner.services import TripRequest, plan_trip
from tests.fakes import DESTINATION, ORIGIN, STRAIGHT, FakeRouting, FakeWeather

NOW = datetime(2026, 12, 15, 14, 0, tzinfo=UTC)
VALID = {
    "origin": {"lat": 39.74, "lon": -104.99},
    "destination": {"lat": 32.78, "lon": -96.8},
    "departure": "2026-12-15T08:00:00-07:00",  # 15:00 UTC
    "load_lb": 40_000,
    "interval_miles": 25,
}


def with_field(**changes):
    return VALID | changes


def errors_for(body):
    with pytest.raises(InvalidInput) as raised:
        parse_trip(body, NOW)
    return raised.value.errors


class TestParseTrip:
    def test_valid_request(self):
        trip = parse_trip(VALID, NOW)

        assert trip == TripRequest(
            origin=(39.74, -104.99),
            destination=(32.78, -96.8),
            departure=datetime(2026, 12, 15, 15, 0, tzinfo=UTC),
            load_lb=40_000,
            interval_miles=25,
        )

    def test_z_means_utc(self):
        trip = parse_trip(with_field(departure="2026-12-15T15:00:00Z"), NOW)

        assert trip.departure == datetime(2026, 12, 15, 15, 0, tzinfo=UTC)

    @pytest.mark.parametrize("load", [0, 200_000, 12_345.5])
    def test_load_range_is_inclusive(self, load):
        assert parse_trip(with_field(load_lb=load), NOW).load_lb == load

    @pytest.mark.parametrize("interval", [10, 25, 50, 25.0])
    def test_the_three_intervals(self, interval):
        assert parse_trip(with_field(interval_miles=interval), NOW).interval_miles == interval

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("origin", None),
            ("origin", [39.74, -104.99]),
            ("origin", {"lat": 39.74}),
            ("origin", {"lat": "39.74", "lon": -104.99}),
            ("origin", {"lat": 91, "lon": -104.99}),
            ("destination", {"lat": 32.78, "lon": -181}),
            ("destination", {"lat": float("nan"), "lon": -96.8}),
            ("departure", None),
            ("departure", 1765810800),
            ("departure", "tomorrow"),
            ("departure", "2026-12-15T15:00:00"),  # no time zone
            ("departure", "2026-12-15T12:59:00Z"),  # more than 1 h ago
            ("departure", "2026-12-22T14:01:00Z"),  # more than 7 days ahead
            ("load_lb", None),
            ("load_lb", "40000"),
            ("load_lb", True),
            ("load_lb", -1),
            ("load_lb", 200_001),
            ("load_lb", float("inf")),
            ("interval_miles", 20),
            ("interval_miles", "25"),
            ("interval_miles", True),
        ],
    )
    def test_each_bad_field_is_named_with_a_reason(self, field, value):
        errors = errors_for(with_field(**{field: value}))

        assert list(errors) == [field]
        assert errors[field]

    def test_departure_edges_are_allowed(self):
        assert parse_trip(with_field(departure="2026-12-15T13:00:00Z"), NOW)
        assert parse_trip(with_field(departure="2026-12-22T14:00:00Z"), NOW)

    def test_origin_and_destination_must_be_a_mile_apart(self):
        errors = errors_for(with_field(destination={"lat": 39.745, "lon": -104.99}))

        assert errors == {"destination": "Destination must be at least 1 mile from the origin."}

    def test_every_bad_field_is_reported_at_once(self):
        errors = errors_for({"load_lb": -5})

        assert set(errors) == {"origin", "destination", "departure", "load_lb", "interval_miles"}

    @pytest.mark.parametrize("body", [[], "trip", None, 3])
    def test_body_must_be_an_object(self, body):
        assert errors_for(body) == {"body": "Expected a JSON object."}


class TestParseQuery:
    def test_returns_the_text(self):
        assert parse_query("paris tx") == "paris tx"

    @pytest.mark.parametrize("query", [None, "x" * 201])
    def test_missing_or_too_long(self, query):
        with pytest.raises(InvalidInput) as raised:
            parse_query(query)

        assert list(raised.value.errors) == ["q"]


class TestTripPlanJson:
    @pytest.fixture
    def body(self):
        trip = TripRequest(ORIGIN, DESTINATION, NOW, 20_000, 25)
        return trip_plan_json(plan_trip(trip, FakeRouting(STRAIGHT), FakeWeather()))

    def test_is_plain_json(self, body):
        assert json.loads(json.dumps(body)) == body

    def test_shape(self, body):
        assert body["risk_levels"] == ["Low", "Moderate", "High", "Severe", "No Travel"]
        assert body["ranking"] == ["A"]
        assert body["recommendation"] == {
            "route_id": "A",
            "reason": "Only route found.",
            "warning": None,
        }
        assert body["warnings"] == []

        (route,) = body["routes"]
        assert route["id"] == "A"
        assert route["miles_by_level"] == [route["length_miles"], 0, 0, 0, 0]
        assert route["average_risk"] == 0
        assert route["no_data_miles"] == 0
        assert route["path"][0] == [40.0, -105.0]

        checkpoint = route["checkpoints"][0]
        assert checkpoint == {
            "mile": 0,
            "lat": 40.0,
            "lon": -105.0,
            "eta": "2026-12-15T14:00:00+00:00",
            "covers_miles": 12.5,
            "weather": {"wind_mph": 5, "rain_in_hr": 0, "snow_in_hr": 0},
            "risk": 0,
        }

    def test_heatmap_cells_have_edges_and_49_hourly_levels(self, body):
        heatmap = body["heatmap"]

        assert heatmap["start"] == "2026-12-15T14:00:00+00:00"
        assert heatmap["hours"] == 49
        cell = heatmap["cells"][0]
        assert set(cell) == {"south", "west", "north", "east", "risk"}
        assert cell["risk"] == [0] * 49

    def test_eta_is_given_in_utc(self):
        denver_time = datetime(2026, 12, 15, 0, 0, tzinfo=timezone(timedelta(hours=-7)))
        trip = TripRequest(ORIGIN, DESTINATION, denver_time, 20_000, 25)

        body = trip_plan_json(plan_trip(trip, FakeRouting(STRAIGHT), FakeWeather()))

        assert body["routes"][0]["checkpoints"][0]["eta"] == "2026-12-15T07:00:00+00:00"

    def test_etas_are_whole_seconds(self):
        trip = TripRequest(ORIGIN, DESTINATION, NOW + timedelta(microseconds=123), 20_000, 25)

        body = trip_plan_json(plan_trip(trip, FakeRouting(STRAIGHT), FakeWeather()))

        assert body["routes"][0]["checkpoints"][0]["eta"] == "2026-12-15T14:00:00+00:00"
