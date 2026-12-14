"""Route ranking and recommendation.

The brief's order is: fewest Severe miles, fewest High miles, lowest average risk, shortest travel
time. No Travel miles are compared before all of those (the brief's list does not mention them).
"""

import pytest

from planner.domain.models import RiskLevel
from planner.domain.ranking import RiskSegment, RouteAssessment, assess, rank

LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL = RiskLevel
HOUR = 3600


def route(route_id: str, duration_s: float = 10 * HOUR, **miles: float) -> RouteAssessment:
    """A route made of one segment per level given, e.g. route("A", low=100, severe=50)."""
    segments = [RiskSegment(m, RiskLevel[name.upper()]) for name, m in miles.items()]
    return assess(route_id, segments, duration_s)


def ids(assessments: list[RouteAssessment]) -> list[str]:
    return [a.route_id for a in assessments]


class TestAssess:
    def test_miles_are_totalled_per_level(self):
        segments = [
            RiskSegment(50, LOW),
            RiskSegment(25, HIGH),
            RiskSegment(50, LOW),
            RiskSegment(10, SEVERE),
        ]

        result = assess("A", segments, duration_s=HOUR)

        assert result.miles_by_level[LOW] == 100
        assert result.miles_by_level[HIGH] == 25
        assert result.miles_by_level[SEVERE] == 10
        assert result.total_miles == 135
        assert result.duration_s == HOUR

    def test_every_level_is_present_even_with_zero_miles(self):
        result = route("A", low=100)

        assert set(result.miles_by_level) == set(RiskLevel)
        assert result.miles_by_level[NO_TRAVEL] == 0

    def test_average_risk_is_weighted_by_distance(self):
        # (0 x 100 + 3 x 50) / 150 = 1.0
        assert route("A", low=100, severe=50).average_risk == pytest.approx(1.0)

    def test_rejects_a_route_without_miles(self):
        with pytest.raises(ValueError):
            assess("A", [], duration_s=HOUR)

    def test_rejects_negative_miles(self):
        with pytest.raises(ValueError):
            assess("A", [RiskSegment(-1, LOW)], duration_s=HOUR)


class TestRankOrder:
    def test_fewest_severe_miles_wins(self):
        result = rank([route("A", low=50, severe=50), route("B", low=90, severe=10)])
        assert ids(result.routes) == ["B", "A"]

    def test_fewest_high_miles_breaks_a_severe_tie(self):
        result = rank([route("A", low=50, high=50), route("B", low=80, high=20)])
        assert ids(result.routes) == ["B", "A"]

    def test_lowest_average_risk_breaks_a_severe_and_high_tie(self):
        result = rank([route("A", moderate=100), route("B", low=60, moderate=40)])
        assert ids(result.routes) == ["B", "A"]

    def test_shortest_time_breaks_a_full_risk_tie(self):
        slow = route("A", duration_s=12 * HOUR, low=100)
        fast = route("B", duration_s=11 * HOUR, low=100)
        assert ids(rank([slow, fast]).routes) == ["B", "A"]

    def test_earlier_criterion_beats_later_ones(self):
        # A is much faster and has less High, but B has fewer Severe miles.
        slow_safe = route("B", duration_s=15 * HOUR, high=300, severe=0, low=100)
        fast_risky = route("A", duration_s=9 * HOUR, severe=1, low=399)
        assert ids(rank([fast_risky, slow_safe]).routes) == ["B", "A"]

    def test_no_travel_miles_rank_before_severe_miles(self):
        blocked = route("A", low=95, no_travel=5)
        severe = route("B", low=90, severe=10)
        assert ids(rank([blocked, severe]).routes) == ["B", "A"]

    def test_three_routes_are_fully_ordered(self):
        routes = [route("A", severe=20, low=80), route("B", high=30, low=70), route("C", low=100)]
        assert ids(rank(routes).routes) == ["C", "B", "A"]


class TestTies:
    def test_mile_differences_under_a_tenth_of_a_mile_are_a_tie(self):
        # A has 0.04 more Severe miles (a tie) and the same average risk to 3 decimals, so A's
        # shorter time must decide. Without the tolerance B would win on Severe miles.
        a = route("A", duration_s=10 * HOUR, low=10_000, severe=10.04)
        b = route("B", duration_s=11 * HOUR, low=10_000, severe=10.0)
        assert ids(rank([a, b]).routes) == ["A", "B"]

    def test_travel_time_is_compared_exactly(self):
        a = route("A", duration_s=47_065, low=800)
        b = route("B", duration_s=47_046, low=800)
        assert ids(rank([a, b]).routes) == ["B", "A"]

    def test_full_tie_keeps_the_input_order(self):
        result = rank([route("A", low=100), route("B", low=100)])

        assert ids(result.routes) == ["A", "B"]
        assert result.recommendation.reason == "Ties with Route B on every criterion."

    def test_rejects_an_empty_list(self):
        with pytest.raises(ValueError):
            rank([])


class TestRecommendation:
    def test_recommends_the_first_ranked_route(self):
        result = rank([route("A", severe=50, low=50), route("B", low=100)])
        assert result.recommendation.route_id == "B"

    @pytest.mark.parametrize(
        ("routes", "expected"),
        [
            pytest.param(
                [route("A", low=100, no_travel=12), route("B", low=112)],
                "Fewer No Travel miles than Route A (0 vs 12 mi).",
                id="no-travel",
            ),
            pytest.param(
                [route("A", severe=350, low=50), route("C", low=400)],
                "Fewer Severe miles than Route A (0 vs 350 mi).",
                id="severe",
            ),
            pytest.param(
                [route("A", high=40.5, low=60), route("B", high=20, low=80)],
                "Fewer High miles than Route A (20 vs 40.5 mi).",
                id="high",
            ),
            pytest.param(
                [route("A", moderate=100), route("B", low=50, moderate=50)],
                "Lower average risk than Route A (0.50 vs 1.00).",
                id="average-risk",
            ),
            pytest.param(
                [route("B", duration_s=48_420, low=100), route("A", duration_s=47_046, low=100)],
                "Shorter travel time than Route B (13h 04m vs 13h 27m).",
                id="travel-time",
            ),
        ],
    )
    def test_reason_names_the_deciding_criterion_with_numbers(self, routes, expected):
        assert rank(routes).recommendation.reason == expected

    def test_single_route(self):
        recommendation = rank([route("A", low=100)]).recommendation

        assert recommendation.route_id == "A"
        assert recommendation.reason == "Only route found."

    def test_no_warning_when_a_route_avoids_no_travel(self):
        result = rank([route("A", low=90, no_travel=10), route("B", low=100)])
        assert result.recommendation.warning is None

    def test_warns_when_every_route_has_no_travel_miles(self):
        result = rank([route("A", low=90, no_travel=10), route("B", low=95, no_travel=5)])

        assert result.recommendation.route_id == "B"
        assert result.recommendation.warning is not None
        assert "No route avoids No Travel conditions" in result.recommendation.warning
