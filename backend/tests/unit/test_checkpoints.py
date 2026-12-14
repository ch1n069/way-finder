from datetime import UTC, datetime, timedelta, timezone
from itertools import pairwise
from math import pi

import pytest

from planner.domain.checkpoints import place_checkpoints
from planner.domain.geo import EARTH_RADIUS_MILES, cumulative_miles, decode_polyline
from tests.fixtures import VALHALLA_DENVER_DALLAS

DEPARTURE = datetime(2026, 12, 15, 8, 0, tzinfo=UTC)
MILES_PER_DEGREE_AT_EQUATOR = EARTH_RADIUS_MILES * pi / 180


def straight_route(*legs: tuple[float, float]):
    """Points along the equator: one leg per (miles, mph), so lengths and speeds are exact."""
    points = [(0.0, 0.0)]
    elapsed = [0.0]
    for miles, mph in legs:
        points.append((0.0, points[-1][1] + miles / MILES_PER_DEGREE_AT_EQUATOR))
        elapsed.append(elapsed[-1] + miles / mph * 3600)
    return points, elapsed


def miles_of(checkpoints):
    return [round(c.mile, 6) for c in checkpoints]


class TestPlacement:
    @pytest.mark.parametrize(
        ("interval", "expected"),
        [
            (10, [0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100]),
            (25, [0, 25, 50, 75, 100]),
            (50, [0, 50, 100]),
        ],
    )
    def test_every_interval_plus_the_destination(self, interval, expected):
        points, elapsed = straight_route((100, 60))

        checkpoints = place_checkpoints(points, elapsed, DEPARTURE, interval)

        assert miles_of(checkpoints) == expected

    def test_destination_is_added_after_a_short_last_gap(self):
        points, elapsed = straight_route((105, 60))

        checkpoints = place_checkpoints(points, elapsed, DEPARTURE, 50)

        assert miles_of(checkpoints) == [0, 50, 100, 105]

    def test_route_shorter_than_the_interval_has_origin_and_destination(self):
        points, elapsed = straight_route((30, 60))

        checkpoints = place_checkpoints(points, elapsed, DEPARTURE, 50)

        assert miles_of(checkpoints) == [0, 30]

    def test_checkpoint_just_before_the_destination_is_dropped(self):
        points, elapsed = straight_route((100.05, 60))

        checkpoints = place_checkpoints(points, elapsed, DEPARTURE, 50)

        assert miles_of(checkpoints) == [0, 50, 100.05]

    def test_positions_are_on_the_route_at_their_mile(self):
        points, elapsed = straight_route((100, 60))

        first, middle, last = place_checkpoints(points, elapsed, DEPARTURE, 50)

        assert (first.lat, first.lon) == pytest.approx(points[0])
        assert middle.lon == pytest.approx(50 / MILES_PER_DEGREE_AT_EQUATOR)
        assert (last.lat, last.lon) == pytest.approx(points[-1])


class TestCoverage:
    def test_each_checkpoint_covers_half_the_gap_to_each_neighbour(self):
        points, elapsed = straight_route((105, 60))

        checkpoints = place_checkpoints(points, elapsed, DEPARTURE, 50)

        # 0-25, 25-75, 75-102.5, 102.5-105
        assert [c.covers_miles for c in checkpoints] == pytest.approx([25, 50, 27.5, 2.5])

    def test_a_single_gap_is_split_evenly(self):
        points, elapsed = straight_route((30, 60))

        checkpoints = place_checkpoints(points, elapsed, DEPARTURE, 50)

        assert [c.covers_miles for c in checkpoints] == pytest.approx([15, 15])


class TestEta:
    def test_constant_speed(self):
        points, elapsed = straight_route((100, 60))

        checkpoints = place_checkpoints(points, elapsed, DEPARTURE, 25)

        assert [c.eta for c in checkpoints] == [
            DEPARTURE + timedelta(minutes=minutes) for minutes in (0, 25, 50, 75, 100)
        ]

    def test_interpolates_within_a_slower_stretch(self):
        # 50 mi at 50 mph (1 h), then 50 mi at 25 mph (2 h): mile 75 is 1 h + 1 h in.
        points, elapsed = straight_route((50, 50), (50, 25))

        checkpoints = place_checkpoints(points, elapsed, DEPARTURE, 25)

        assert [c.eta - DEPARTURE for c in checkpoints] == [
            timedelta(hours=hours) for hours in (0, 0.5, 1, 2, 3)
        ]

    def test_keeps_the_departure_timezone(self):
        denver_time = datetime(2026, 12, 15, 8, 0, tzinfo=timezone(timedelta(hours=-7)))
        points, elapsed = straight_route((60, 60))

        last = place_checkpoints(points, elapsed, denver_time, 50)[-1]

        assert last.eta == datetime(2026, 12, 15, 9, 0, tzinfo=timezone(timedelta(hours=-7)))
        assert last.eta.utcoffset() == timedelta(hours=-7)


@pytest.mark.parametrize("route", VALHALLA_DENVER_DALLAS, ids=["route-0", "route-1", "route-2"])
@pytest.mark.parametrize("interval", [10, 25, 50])
def test_real_valhalla_route(route, interval):
    points = decode_polyline(route["shape"])
    elapsed = [mile / 60 * 3600 for mile in cumulative_miles(points)]  # 60 mph throughout

    checkpoints = place_checkpoints(points, elapsed, DEPARTURE, interval)

    *interval_checkpoints, destination = checkpoints
    assert destination.mile == pytest.approx(route["length_miles"], rel=1e-4)
    assert [c.mile for c in interval_checkpoints] == [
        i * interval for i in range(len(checkpoints) - 1)
    ]
    assert destination.mile - interval_checkpoints[-1].mile <= interval
    assert sum(c.covers_miles for c in checkpoints) == pytest.approx(destination.mile)
    assert all(a.eta < b.eta for a, b in pairwise(checkpoints))


class TestValidation:
    POINTS, ELAPSED = straight_route((100, 60))

    @pytest.mark.parametrize(
        ("points", "elapsed", "departure", "interval"),
        [
            pytest.param(POINTS, ELAPSED, DEPARTURE, 0, id="zero-interval"),
            pytest.param(POINTS, ELAPSED, DEPARTURE, -10, id="negative-interval"),
            pytest.param(POINTS[:1], ELAPSED[:1], DEPARTURE, 10, id="one-point"),
            pytest.param(POINTS, ELAPSED[:1], DEPARTURE, 10, id="elapsed-length-mismatch"),
            pytest.param(POINTS, [10.0, 5.0], DEPARTURE, 10, id="elapsed-goes-backwards"),
            pytest.param(POINTS, [-1.0, 5.0], DEPARTURE, 10, id="negative-elapsed"),
            pytest.param(POINTS, ELAPSED, datetime(2026, 12, 15, 8), 10, id="naive-departure"),
            pytest.param([(1.0, 1.0), (1.0, 1.0)], [0.0, 0.0], DEPARTURE, 10, id="zero-length"),
        ],
    )
    def test_rejects_bad_input(self, points, elapsed, departure, interval):
        with pytest.raises(ValueError):
            place_checkpoints(points, elapsed, departure, interval)
