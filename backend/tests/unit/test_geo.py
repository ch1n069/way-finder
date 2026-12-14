from math import pi

import pytest

from planner.domain.geo import (
    EARTH_RADIUS_MILES,
    cumulative_miles,
    decode_polyline,
    haversine_miles,
    point_at,
    segment_at,
    thin_points,
)
from tests.fixtures import VALHALLA_DENVER_DALLAS as VALHALLA_ROUTES

DENVER = (39.7392, -104.9903)
DALLAS = (32.7767, -96.7970)

# Google's documented example: (38.5, -120.2), (40.7, -120.95), (43.252, -126.453) at precision 5.
GOOGLE_EXAMPLE = "_p~iF~ps|U_ulLnnqC_mqNvxq`@"


def approx_points(points):
    return [pytest.approx(point) for point in points]


class TestHaversine:
    def test_denver_to_dallas(self):
        assert haversine_miles(DENVER, DALLAS) == pytest.approx(663.3, abs=0.1)

    def test_same_point_is_zero(self):
        assert haversine_miles(DENVER, DENVER) == 0

    def test_is_symmetric(self):
        assert haversine_miles(DENVER, DALLAS) == pytest.approx(haversine_miles(DALLAS, DENVER))

    def test_one_degree_of_latitude_is_a_360th_of_the_circumference(self):
        assert haversine_miles((0, 0), (1, 0)) == pytest.approx(2 * pi * EARTH_RADIUS_MILES / 360)


class TestDecodePolyline:
    def test_googles_example_at_precision_5(self):
        assert decode_polyline(GOOGLE_EXAMPLE, precision=5) == approx_points(
            [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]
        )

    def test_precision_6_is_the_default(self):
        # Same integers, divided by 10^6 instead of 10^5.
        assert decode_polyline(GOOGLE_EXAMPLE) == approx_points(
            [(3.85, -12.02), (4.07, -12.095), (4.3252, -12.6453)]
        )

    def test_empty_string_has_no_points(self):
        assert decode_polyline("") == []


@pytest.mark.parametrize("route", VALHALLA_ROUTES, ids=["route-0", "route-1", "route-2"])
class TestRealValhallaRoute:
    """A real Denver -> Dallas truck response: our distances must match what Valhalla reports."""

    def test_runs_from_denver_to_dallas(self, route):
        points = decode_polyline(route["shape"])

        assert haversine_miles(points[0], DENVER) < 0.1
        assert haversine_miles(points[-1], DALLAS) < 0.1

    def test_has_every_shape_point_the_maneuvers_refer_to(self, route):
        points = decode_polyline(route["shape"])

        assert route["maneuvers"][-1]["end_shape_index"] == len(points) - 1

    def test_total_matches_valhallas_length(self, route):
        total = cumulative_miles(decode_polyline(route["shape"]))[-1]

        assert total == pytest.approx(route["length_miles"], rel=1e-4)

    def test_each_maneuver_matches_valhallas_length(self, route):
        miles = cumulative_miles(decode_polyline(route["shape"]))

        for maneuver in route["maneuvers"]:
            ours = miles[maneuver["end_shape_index"]] - miles[maneuver["begin_shape_index"]]
            assert ours == pytest.approx(maneuver["length"], abs=0.01)


class TestCumulativeMiles:
    def test_starts_at_zero_and_adds_each_segment(self):
        points = [DENVER, (36, -100), DALLAS]

        result = cumulative_miles(points)

        assert result[0] == 0
        assert result[1] == pytest.approx(haversine_miles(DENVER, (36, -100)))
        assert result[2] == pytest.approx(
            haversine_miles(DENVER, (36, -100)) + haversine_miles((36, -100), DALLAS)
        )

    def test_single_point_is_zero_miles(self):
        assert cumulative_miles([DENVER]) == [0.0]


class TestSegmentAt:
    CUMULATIVE = [0.0, 10.0, 30.0]

    @pytest.mark.parametrize(
        ("mile", "expected"),
        [
            (0, (0, 0.0)),
            (5, (0, 0.5)),
            (10, (1, 0.0)),
            (25, (1, 0.75)),
            (30, (1, 1.0)),
        ],
    )
    def test_finds_segment_and_fraction(self, mile, expected):
        assert segment_at(self.CUMULATIVE, mile) == expected

    def test_zero_length_segment_does_not_divide_by_zero(self):
        # Repeated shape points give a segment of length 0.
        assert segment_at([0.0, 0.0, 10.0], 0) == (1, 0.0)

    @pytest.mark.parametrize("mile", [-0.1, 30.1])
    def test_rejects_miles_outside_the_route(self, mile):
        with pytest.raises(ValueError):
            segment_at(self.CUMULATIVE, mile)

    def test_rejects_a_route_with_one_point(self):
        with pytest.raises(ValueError):
            segment_at([0.0], 0)


class TestPointAt:
    POINTS = [(0.0, 0.0), (0.0, 1.0), (1.0, 1.0)]

    def test_ends_are_the_first_and_last_points(self):
        cumulative = cumulative_miles(self.POINTS)

        assert point_at(self.POINTS, cumulative, 0) == pytest.approx((0.0, 0.0))
        assert point_at(self.POINTS, cumulative, cumulative[-1]) == pytest.approx((1.0, 1.0))

    def test_halfway_along_a_segment_is_its_midpoint(self):
        cumulative = cumulative_miles(self.POINTS)

        assert point_at(self.POINTS, cumulative, cumulative[1] / 2) == pytest.approx((0.0, 0.5))

    def test_on_a_shape_point_returns_that_point(self):
        cumulative = cumulative_miles(self.POINTS)

        assert point_at(self.POINTS, cumulative, cumulative[1]) == pytest.approx((0.0, 1.0))


class TestThinPoints:
    def test_keeps_both_ends_and_drops_points_closer_than_the_gap(self):
        # About 0.07 mi between neighbours along a meridian.
        points = [(39.0 + i * 0.001, -105.0) for i in range(11)]

        thinned = thin_points(points, 0.1)

        assert thinned[0] == points[0] and thinned[-1] == points[-1]
        assert thinned == points[::2]

    def test_every_kept_point_is_at_least_the_gap_from_the_last(self):
        points = decode_polyline(VALHALLA_ROUTES[0]["shape"])

        thinned = thin_points(points, 0.1)

        gaps = [haversine_miles(a, b) for a, b in zip(thinned, thinned[1:-1])]
        assert min(gaps) >= 0.1

    def test_a_real_route_keeps_its_length(self):
        points = decode_polyline(VALHALLA_ROUTES[0]["shape"])

        thinned = thin_points(points, 0.1)

        assert len(thinned) < len(points) / 2
        assert cumulative_miles(thinned)[-1] == pytest.approx(
            cumulative_miles(points)[-1], rel=0.005
        )

    @pytest.mark.parametrize("points", [[], [DENVER], [DENVER, DENVER]])
    def test_short_lists_are_returned_as_they_are(self, points):
        assert thin_points(points, 0.1) == points
