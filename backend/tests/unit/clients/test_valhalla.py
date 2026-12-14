from itertools import pairwise

import pytest

from planner.clients.http import NoRouteFound, UpstreamError
from planner.clients.valhalla import (
    ValhallaClient,
    detour_points,
    elapsed_per_point,
    is_distinct,
    parse_routes,
    shared_road,
)
from planner.domain.geo import haversine_miles
from planner.domain.models import Route
from tests.conftest import StubSession, json_response
from tests.fixtures import VALHALLA_DENVER_DALLAS_RESPONSE as RESPONSE

DENVER = (39.7392, -104.9903)
DALLAS = (32.7767, -96.7970)
LOAD_LB = 40_000

MAIN, ALT_1, ALT_2 = RESPONSE["trip"], *(a["trip"] for a in RESPONSE["alternates"])


def only(*trips):
    """A Valhalla response holding just these trips: the first as the main route."""
    first, *rest = trips
    return json_response({"trip": first, "alternates": [{"trip": t} for t in rest]})


def error(code, status=400):
    return json_response({"error_code": code, "error": "...", "status_code": status}, status=status)


def client(*responses):
    session = StubSession(*responses)
    return ValhallaClient(session, base_url="https://valhalla.test"), session


class TestParseRoutes:
    def test_main_route_and_alternates_in_order(self):
        routes = parse_routes(RESPONSE)

        assert [round(r.length_miles, 1) for r in routes] == [885.4, 796.9, 854.2]
        assert [round(r.duration_s) for r in routes] == [47046, 46346, 48419]

    def test_shape_runs_from_denver_to_dallas(self):
        for route in parse_routes(RESPONSE):
            assert haversine_miles(route.points[0], DENVER) < 0.1
            assert haversine_miles(route.points[-1], DALLAS) < 0.1
            assert len(route.elapsed_s) == len(route.points)

    def test_driving_time_reaches_the_trip_time_and_never_goes_back(self):
        for route in parse_routes(RESPONSE):
            assert route.elapsed_s[0] == 0
            assert route.elapsed_s[-1] == pytest.approx(route.duration_s, abs=1)
            assert all(a <= b for a, b in pairwise(route.elapsed_s))

    def test_driving_time_matches_valhalla_at_every_maneuver_end(self):
        route = parse_routes(RESPONSE)[0]

        total = 0.0
        for maneuver in MAIN["legs"][0]["maneuvers"]:
            total += maneuver["time"]
            assert route.elapsed_s[maneuver["end_shape_index"]] == pytest.approx(total, abs=0.01)

    @pytest.mark.parametrize(
        "body",
        [{}, {"trip": {}}, {"trip": {"legs": []}}, {"trip": {**MAIN, "legs": MAIN["legs"] * 2}}],
        ids=["no-trip", "empty-trip", "no-legs", "two-legs"],
    )
    def test_unexpected_shape_is_an_upstream_error(self, body):
        with pytest.raises(UpstreamError, match="unexpected response"):
            parse_routes(body)


class TestElapsedPerPoint:
    # Three points 1 degree of longitude apart on the equator: two equal-length stretches.
    POINTS = [(0.0, 0.0), (0.0, 1.0), (0.0, 2.0)]

    def test_spreads_each_maneuver_time_by_distance(self):
        maneuvers = [
            {"begin_shape_index": 0, "end_shape_index": 2, "time": 100},
            {"begin_shape_index": 2, "end_shape_index": 2, "time": 0},  # arrival
        ]

        assert elapsed_per_point(self.POINTS, maneuvers) == pytest.approx([0, 50, 100])

    def test_maneuvers_add_up(self):
        maneuvers = [
            {"begin_shape_index": 0, "end_shape_index": 1, "time": 30},
            {"begin_shape_index": 1, "end_shape_index": 2, "time": 90},
        ]

        assert elapsed_per_point(self.POINTS, maneuvers) == pytest.approx([0, 30, 120])


class TestRequest:
    def test_asks_for_a_truck_route_with_two_alternates(self):
        valhalla, session = client(json_response(RESPONSE))

        valhalla.fetch_routes(DENVER, DALLAS, LOAD_LB)

        (request,) = session.requests
        assert request["url"] == "https://valhalla.test/route"
        assert request["json"] == {
            "locations": [
                {"lat": DENVER[0], "lon": DENVER[1], "type": "break"},
                {"lat": DALLAS[0], "lon": DALLAS[1], "type": "break"},
            ],
            "costing": "truck",
            "costing_options": {"truck": {"weight": 18.14}},  # 40,000 lb in metric tons
            "alternates": 2,
            "units": "miles",
        }

    def test_three_routes_from_one_request(self):
        valhalla, session = client(json_response(RESPONSE))

        routes = valhalla.fetch_routes(DENVER, DALLAS, LOAD_LB)

        assert len(routes) == 3
        assert len(session.requests) == 1


class TestCache:
    def test_same_trip_is_served_from_cache(self):
        valhalla, session = client(
            json_response(RESPONSE)
        )  # one response: a second request would fail

        first = valhalla.fetch_routes(DENVER, DALLAS, LOAD_LB)
        second = valhalla.fetch_routes(DENVER, DALLAS, LOAD_LB)

        assert first == second
        assert len(session.requests) == 1

    def test_different_load_is_a_new_request(self):
        valhalla, session = client(json_response(RESPONSE), json_response(RESPONSE))

        valhalla.fetch_routes(DENVER, DALLAS, LOAD_LB)
        valhalla.fetch_routes(DENVER, DALLAS, 10_000)

        assert len(session.requests) == 2

    def test_failures_are_not_cached(self):
        valhalla, session = client(error(500, status=500), json_response(RESPONSE))

        with pytest.raises(UpstreamError):
            valhalla.fetch_routes(DENVER, DALLAS, LOAD_LB)

        assert len(valhalla.fetch_routes(DENVER, DALLAS, LOAD_LB)) == 3


class TestDetours:
    def test_fills_up_to_three_routes_through_detour_points(self):
        valhalla, session = client(only(MAIN), only(ALT_1), only(ALT_2))

        routes = valhalla.fetch_routes(DENVER, DALLAS, LOAD_LB)

        assert [round(r.length_miles) for r in routes] == [885, 797, 854]
        detour_request = session.requests[1]["json"]
        assert [loc["type"] for loc in detour_request["locations"]] == ["break", "through", "break"]
        assert detour_request["alternates"] == 0

    def test_stops_once_there_are_three(self):
        valhalla, session = client(only(MAIN, ALT_1), only(ALT_2))

        routes = valhalla.fetch_routes(DENVER, DALLAS, LOAD_LB)

        assert len(routes) == 3
        assert len(session.requests) == 2

    def test_drops_a_detour_that_repeats_an_existing_route(self):
        valhalla, session = client(only(MAIN, ALT_1), only(MAIN), only(ALT_2))

        routes = valhalla.fetch_routes(DENVER, DALLAS, LOAD_LB)

        assert [round(r.length_miles) for r in routes] == [885, 797, 854]

    def test_skips_a_detour_that_cannot_be_routed(self):
        valhalla, _ = client(only(MAIN, ALT_1), error(171), only(ALT_2))

        assert len(valhalla.fetch_routes(DENVER, DALLAS, LOAD_LB)) == 3

    def test_returns_fewer_routes_when_no_detour_helps(self):
        valhalla, _ = client(only(MAIN, ALT_1), only(MAIN), error(154))

        assert len(valhalla.fetch_routes(DENVER, DALLAS, LOAD_LB)) == 2

    def test_detour_points_sit_beside_the_midpoint(self):
        trip_miles = haversine_miles(DENVER, DALLAS)
        midpoint = ((DENVER[0] + DALLAS[0]) / 2, (DENVER[1] + DALLAS[1]) / 2)

        left, right = detour_points(DENVER, DALLAS)

        for point in (left, right):
            assert haversine_miles(point, midpoint) == pytest.approx(0.15 * trip_miles, rel=0.05)
            # Beside the trip, not along it: about as far from both ends.
            assert haversine_miles(point, DENVER) == pytest.approx(
                haversine_miles(point, DALLAS), rel=0.05
            )
        assert haversine_miles(left, right) == pytest.approx(0.3 * trip_miles, rel=0.05)


class TestDistinct:
    ROUTES = parse_routes(RESPONSE)

    def test_a_route_shares_all_of_its_road_with_itself(self):
        assert shared_road(self.ROUTES[0], self.ROUTES[0]) == 1

    def test_valhallas_alternates_count_as_distinct(self):
        main, alt_1, alt_2 = self.ROUTES

        assert is_distinct(alt_2, [main, alt_1])

    def test_the_same_road_is_not_distinct(self):
        assert not is_distinct(self.ROUTES[0], self.ROUTES[1:] + self.ROUTES[:1])

    def test_a_much_longer_way_round_is_not_distinct(self):
        main = self.ROUTES[0]
        long_way = Route(
            points=self.ROUTES[1].points,
            elapsed_s=self.ROUTES[1].elapsed_s,
            length_miles=main.length_miles * 1.51,
            duration_s=self.ROUTES[1].duration_s,
        )

        assert not is_distinct(long_way, [main])


class TestErrors:
    @pytest.mark.parametrize(
        ("code", "message"),
        [
            (154, "too long"),
            (171, "No road found near"),
            (442, "No road route connects"),
        ],
    )
    def test_unroutable_trip_is_no_route_found(self, code, message):
        valhalla, _ = client(error(code))

        with pytest.raises(NoRouteFound, match=message):
            valhalla.fetch_routes(DENVER, DALLAS, LOAD_LB)

    def test_other_errors_are_upstream_errors(self):
        valhalla, _ = client(error(999, status=500))

        with pytest.raises(UpstreamError, match="HTTP 500"):
            valhalla.fetch_routes(DENVER, DALLAS, LOAD_LB)
