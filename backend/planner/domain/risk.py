"""Weather risk classification, as specified in the assessment brief.

Each condition (wind, rain, snow) is graded on its own scale, wind is then raised by the load rules,
and the worst of the three is the checkpoint's risk.
"""

from dataclasses import dataclass

from planner.domain.models import RiskLevel, Weather


@dataclass(frozen=True, slots=True)
class Threshold:
    """The value at which a condition reaches `level`."""

    level: RiskLevel
    value: float
    inclusive: bool = True  # True: reached at `value`; False: only above it

    def is_reached_by(self, measured: float) -> bool:
        return measured >= self.value if self.inclusive else measured > self.value


@dataclass(frozen=True, slots=True)
class LoadRule:
    """Heavy loads in strong wind are riskier than the wind alone suggests."""

    min_wind_mph: float  # inclusive
    max_wind_mph: float  # exclusive
    min_load_lb: float  # rule applies above this load
    level: RiskLevel

    def applies_to(self, wind_mph: float, load_lb: float) -> bool:
        return self.min_wind_mph <= wind_mph < self.max_wind_mph and load_lb > self.min_load_lb


# Lower bounds are inclusive (25 mph is Moderate). The brief writes the top rain and snow bands as
# "> 1.00" and "> 3.0", so those two are exclusive.
WIND_THRESHOLDS = (
    Threshold(RiskLevel.MODERATE, 25),
    Threshold(RiskLevel.HIGH, 35),
    Threshold(RiskLevel.SEVERE, 45),
    Threshold(RiskLevel.NO_TRAVEL, 55),
)
RAIN_THRESHOLDS = (
    Threshold(RiskLevel.MODERATE, 0.10),
    Threshold(RiskLevel.HIGH, 0.25),
    Threshold(RiskLevel.SEVERE, 0.50),
    Threshold(RiskLevel.NO_TRAVEL, 1.00, inclusive=False),
)
SNOW_THRESHOLDS = (
    Threshold(RiskLevel.MODERATE, 0.5),
    Threshold(RiskLevel.HIGH, 1.0),
    Threshold(RiskLevel.SEVERE, 2.0),
    Threshold(RiskLevel.NO_TRAVEL, 3.0, inclusive=False),
)

# The brief's third load rule (55 mph or more is No Travel for any load) is already the top wind band.
LOAD_RULES = (
    LoadRule(min_wind_mph=45, max_wind_mph=55, min_load_lb=30_000, level=RiskLevel.NO_TRAVEL),
    LoadRule(min_wind_mph=35, max_wind_mph=45, min_load_lb=40_000, level=RiskLevel.SEVERE),
)


def level_for(measured: float, thresholds: tuple[Threshold, ...]) -> RiskLevel:
    return max(
        (t.level for t in thresholds if t.is_reached_by(measured)),
        default=RiskLevel.LOW,
    )


def wind_level(wind_mph: float, load_lb: float) -> RiskLevel:
    by_load = [rule.level for rule in LOAD_RULES if rule.applies_to(wind_mph, load_lb)]
    return max([level_for(wind_mph, WIND_THRESHOLDS), *by_load])


def classify(weather: Weather, load_lb: float) -> RiskLevel:
    return max(
        wind_level(weather.wind_mph, load_lb),
        level_for(weather.rain_in_hr, RAIN_THRESHOLDS),
        level_for(weather.snow_in_hr, SNOW_THRESHOLDS),
    )
