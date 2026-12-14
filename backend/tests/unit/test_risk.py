"""Risk rules from the assessment brief.

Bands are continuous and each lower bound is inclusive (25 mph is Moderate, 0.25 in/hr of rain is
High). The top rain and snow bands are written "> 1.00" and "> 3.0", so exactly 1.00 in/hr of rain
and 3.0 in/hr of snow are still Severe.
"""

import pytest

from planner.domain.models import RiskLevel, Weather
from planner.domain.risk import classify

LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL = RiskLevel

LIGHT_LOAD = 0


def weather(wind_mph: float = 0.0, rain_in_hr: float = 0.0, snow_in_hr: float = 0.0) -> Weather:
    return Weather(wind_mph=wind_mph, rain_in_hr=rain_in_hr, snow_in_hr=snow_in_hr)


class TestBands:
    @pytest.mark.parametrize(
        ("wind", "expected"),
        [
            (0, LOW),
            (24.9, LOW),
            (25, MODERATE),
            (34.9, MODERATE),
            (35, HIGH),
            (44.9, HIGH),
            (45, SEVERE),
            (54.9, SEVERE),
            (55, NO_TRAVEL),
            (80, NO_TRAVEL),
        ],
    )
    def test_wind(self, wind, expected):
        assert classify(weather(wind_mph=wind), LIGHT_LOAD) == expected

    @pytest.mark.parametrize(
        ("rain", "expected"),
        [
            (0, LOW),
            (0.09, LOW),
            (0.10, MODERATE),
            (0.24, MODERATE),
            (0.25, HIGH),
            (0.49, HIGH),
            (0.50, SEVERE),
            (1.00, SEVERE),
            (1.01, NO_TRAVEL),
        ],
    )
    def test_rain(self, rain, expected):
        assert classify(weather(rain_in_hr=rain), LIGHT_LOAD) == expected

    @pytest.mark.parametrize(
        ("snow", "expected"),
        [
            (0, LOW),
            (0.49, LOW),
            (0.5, MODERATE),
            (0.99, MODERATE),
            (1.0, HIGH),
            (1.99, HIGH),
            (2.0, SEVERE),
            (3.0, SEVERE),
            (3.01, NO_TRAVEL),
        ],
    )
    def test_snow(self, snow, expected):
        assert classify(weather(snow_in_hr=snow), LIGHT_LOAD) == expected


class TestLoadRules:
    @pytest.mark.parametrize("load", [0, 10_000, 80_000])
    def test_55_mph_or_more_is_no_travel_for_any_load(self, load):
        assert classify(weather(wind_mph=55), load) == NO_TRAVEL

    @pytest.mark.parametrize(
        ("wind", "load", "expected"),
        [
            (45, 30_000, SEVERE),
            (45, 30_001, NO_TRAVEL),
            (54.9, 30_001, NO_TRAVEL),
            (44.9, 30_001, HIGH),
        ],
    )
    def test_45_to_54_mph_is_no_travel_above_30000_lb(self, wind, load, expected):
        assert classify(weather(wind_mph=wind), load) == expected

    @pytest.mark.parametrize(
        ("wind", "load", "expected"),
        [
            (35, 40_000, HIGH),
            (35, 40_001, SEVERE),
            (44.9, 40_001, SEVERE),
            (34.9, 40_001, MODERATE),
        ],
    )
    def test_35_to_44_mph_is_severe_above_40000_lb(self, wind, load, expected):
        assert classify(weather(wind_mph=wind), load) == expected

    def test_heavy_load_alone_does_not_raise_risk_in_light_wind(self):
        assert classify(weather(wind_mph=20), 80_000) == LOW

    def test_load_rules_never_lower_the_level_from_rain_or_snow(self):
        # Wind with this load is Severe, snow is No Travel: the load rule must not cap it at Severe.
        assert classify(weather(wind_mph=40, snow_in_hr=3.5), 41_000) == NO_TRAVEL


@pytest.mark.parametrize(
    ("conditions", "expected"),
    [
        (weather(wind_mph=30, rain_in_hr=0.30), HIGH),  # Moderate wind, High rain
        (weather(wind_mph=50, snow_in_hr=0.6), SEVERE),  # Severe wind, Moderate snow
        (weather(rain_in_hr=0.12, snow_in_hr=2.5), SEVERE),  # Moderate rain, Severe snow
    ],
)
def test_worst_condition_wins(conditions, expected):
    assert classify(conditions, LIGHT_LOAD) == expected


class TestRiskLevel:
    def test_levels_are_ordered_from_low_to_no_travel(self):
        assert LOW < MODERATE < HIGH < SEVERE < NO_TRAVEL
        assert [level.value for level in RiskLevel] == [0, 1, 2, 3, 4]

    def test_labels_match_the_brief(self):
        labels = [level.label for level in RiskLevel]
        assert labels == ["Low", "Moderate", "High", "Severe", "No Travel"]
