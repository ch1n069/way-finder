from math import floor

import pytest

from planner.domain.corridor import CELL_DEG, corridor_cells
from planner.domain.geo import decode_polyline, haversine_miles
from tests.fixtures import VALHALLA_DENVER_DALLAS

# A route about 0.07 mi long at (0, 0): the nearest cell centres are (+-0.25, +-0.25), 24.5 mi away.
TINY_ROUTE = [(0.0, 0.0), (0.0, 0.001)]
REAL_ROUTES = [decode_polyline(route["shape"]) for route in VALHALLA_DENVER_DALLAS]


def centres(cells):
    return {(c.lat, c.lon) for c in cells}


def cell_key(lat, lon, cell_deg=CELL_DEG):
    return floor(lat / cell_deg), floor(lon / cell_deg)


class TestBuffer:
    def test_keeps_only_the_four_cells_around_the_point_within_30_miles(self):
        cells = corridor_cells([TINY_ROUTE], buffer_miles=30)

        assert centres(cells) == {(-0.25, -0.25), (-0.25, 0.25), (0.25, -0.25), (0.25, 0.25)}

    def test_a_wider_buffer_reaches_the_next_ring_but_not_its_corners(self):
        # Centres like (0.75, 0.25) are about 54.7 mi away; corners like (0.75, 0.75) about 73 mi.
        cells = corridor_cells([TINY_ROUTE], buffer_miles=60)

        assert len(cells) == 12
        assert (0.75, 0.25) in centres(cells)
        assert (0.75, 0.75) not in centres(cells)

    def test_every_kept_centre_is_within_the_buffer(self):
        cells = corridor_cells([TINY_ROUTE], buffer_miles=60)

        assert all(haversine_miles((0.0, 0.0), (c.lat, c.lon)) <= 60.1 for c in cells)


class TestCells:
    def test_centre_is_in_the_middle_of_the_edges(self):
        for cell in corridor_cells([TINY_ROUTE]):
            assert cell.north - cell.south == CELL_DEG
            assert cell.east - cell.west == CELL_DEG
            assert cell.lat == (cell.south + cell.north) / 2
            assert cell.lon == (cell.west + cell.east) / 2

    def test_cells_are_on_the_fixed_grid(self):
        cells = corridor_cells([[(39.74, -104.99), (39.80, -104.90)]])

        assert all(c.south % CELL_DEG == 0 and c.west % CELL_DEG == 0 for c in cells)

    def test_ordered_south_west_first(self):
        cells = corridor_cells(REAL_ROUTES)

        assert cells == sorted(cells, key=lambda c: (c.south, c.west))

    def test_custom_cell_size(self):
        cells = corridor_cells([TINY_ROUTE], cell_deg=1.0, buffer_miles=50)

        assert centres(cells) == {(-0.5, -0.5), (-0.5, 0.5), (0.5, -0.5), (0.5, 0.5)}


class TestRealRoutes:
    def test_every_route_point_is_inside_a_kept_cell(self):
        kept = {cell_key(c.lat, c.lon) for c in corridor_cells(REAL_ROUTES)}

        for points in REAL_ROUTES:
            assert {cell_key(lat, lon) for lat, lon in points} <= kept

    def test_overlapping_routes_share_cells(self):
        each = [corridor_cells([points]) for points in REAL_ROUTES]
        combined = corridor_cells(REAL_ROUTES)

        assert centres(combined) == set().union(*(centres(cells) for cells in each))
        assert len(combined) < sum(len(cells) for cells in each)

    def test_same_route_twice_adds_nothing(self):
        assert corridor_cells([REAL_ROUTES[0], REAL_ROUTES[0]]) == corridor_cells([REAL_ROUTES[0]])

    def test_cell_count_stays_small_enough_to_fetch(self):
        # 3 routes of 800-900 mi: two batched weather requests of 100 points each.
        assert 150 <= len(corridor_cells(REAL_ROUTES)) <= 200


class TestValidation:
    @pytest.mark.parametrize(
        ("routes", "kwargs"),
        [
            pytest.param([], {}, id="no-routes"),
            pytest.param([TINY_ROUTE], {"cell_deg": 0}, id="zero-cell-size"),
            pytest.param([TINY_ROUTE], {"buffer_miles": -1}, id="negative-buffer"),
            pytest.param([[(0.0, 0.0)]], {}, id="one-point-route"),
        ],
    )
    def test_rejects_bad_input(self, routes, kwargs):
        with pytest.raises(ValueError):
            corridor_cells(routes, **kwargs)
