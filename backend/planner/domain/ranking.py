"""Route summaries, ranking and the recommendation.

Routes are compared on CRITERIA, in order; a later criterion only matters when every earlier one ties.
The same table drives the sort and the human-readable reason, so they cannot disagree.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from planner.domain.models import RiskLevel

# Distances come from interpolating along route shapes, so tiny differences are noise.
MILES_DECIMALS = 1
AVERAGE_RISK_DECIMALS = 3


@dataclass(frozen=True, slots=True)
class RiskSegment:
    """A stretch of road and the risk level it was classified at."""

    miles: float
    level: RiskLevel


@dataclass(frozen=True, slots=True)
class RouteAssessment:
    """A route's summary: what the route cards show and what the ranking compares."""

    route_id: str
    miles_by_level: Mapping[RiskLevel, float]
    total_miles: float
    average_risk: float  # distance-weighted, 0 (Low) to 4 (No Travel)
    duration_s: float


@dataclass(frozen=True, slots=True)
class Recommendation:
    route_id: str
    reason: str
    warning: str | None = None


@dataclass(frozen=True, slots=True)
class Ranking:
    routes: list[RouteAssessment]  # best first
    recommendation: Recommendation


@dataclass(frozen=True, slots=True)
class Criterion:
    key: Callable[[RouteAssessment], float]  # lower is better
    better: str  # "Fewer Severe miles"
    show: Callable[[float], str]
    unit: str = ""  # written once after the pair: "(0 vs 350 mi)"


def _format_miles(miles: float) -> str:
    return f"{miles:,g}"


def _format_duration(seconds: float) -> str:
    hours, minutes = divmod(round(seconds / 60), 60)
    return f"{hours}h {minutes:02d}m"


def _miles_at(level: RiskLevel) -> Callable[[RouteAssessment], float]:
    return lambda a: round(a.miles_by_level[level], MILES_DECIMALS)


# No Travel is not in the brief's list; it ranks first so a route the rules say not to drive
# can never beat one that only has Severe miles.
CRITERIA = (
    Criterion(_miles_at(RiskLevel.NO_TRAVEL), "Fewer No Travel miles", _format_miles, " mi"),
    Criterion(_miles_at(RiskLevel.SEVERE), "Fewer Severe miles", _format_miles, " mi"),
    Criterion(_miles_at(RiskLevel.HIGH), "Fewer High miles", _format_miles, " mi"),
    Criterion(
        lambda a: round(a.average_risk, AVERAGE_RISK_DECIMALS),
        "Lower average risk",
        "{:.2f}".format,
    ),
    Criterion(lambda a: a.duration_s, "Shorter travel time", _format_duration),
)

ALL_ROUTES_BLOCKED_WARNING = (
    "No route avoids No Travel conditions. Consider a different departure time."
)


def assess(route_id: str, segments: Sequence[RiskSegment], duration_s: float) -> RouteAssessment:
    if any(segment.miles < 0 for segment in segments):
        raise ValueError(f"Route {route_id} has a segment with negative miles")
    total = sum(segment.miles for segment in segments)
    if total <= 0:
        raise ValueError(f"Route {route_id} has no miles to assess")

    miles_by_level = dict.fromkeys(RiskLevel, 0.0)
    for segment in segments:
        miles_by_level[segment.level] += segment.miles

    return RouteAssessment(
        route_id=route_id,
        miles_by_level=miles_by_level,
        total_miles=total,
        average_risk=sum(level * miles for level, miles in miles_by_level.items()) / total,
        duration_s=duration_s,
    )


def rank(assessments: Sequence[RouteAssessment]) -> Ranking:
    if not assessments:
        raise ValueError("Cannot rank an empty list of routes")
    # sorted() is stable, so fully tied routes keep their input order.
    routes = sorted(assessments, key=lambda a: tuple(c.key(a) for c in CRITERIA))
    return Ranking(routes=routes, recommendation=_recommend(routes))


def _recommend(ranked: list[RouteAssessment]) -> Recommendation:
    best = ranked[0]
    # No Travel ranks first, so if the best route has any, every route does.
    warning = ALL_ROUTES_BLOCKED_WARNING if CRITERIA[0].key(best) > 0 else None
    if len(ranked) == 1:
        return Recommendation(best.route_id, "Only route found.", warning)

    runner_up = ranked[1]
    for criterion in CRITERIA:
        ours, theirs = criterion.key(best), criterion.key(runner_up)
        if ours != theirs:
            reason = (
                f"{criterion.better} than Route {runner_up.route_id} "
                f"({criterion.show(ours)} vs {criterion.show(theirs)}{criterion.unit})."
            )
            return Recommendation(best.route_id, reason, warning)
    return Recommendation(
        best.route_id, f"Ties with Route {runner_up.route_id} on every criterion.", warning
    )
