"""Recorded upstream responses, so tests never touch the network."""

import json
from pathlib import Path

FIXTURES_DIR = Path(__file__).parent

# Real Valhalla truck response Denver -> Dallas (3 routes), trimmed to the fields the client reads.
VALHALLA_DENVER_DALLAS_RESPONSE = json.loads(
    (FIXTURES_DIR / "valhalla_denver_dallas.json").read_text()
)

# The same 3 routes, flattened for the geometry tests.
VALHALLA_DENVER_DALLAS = [
    {
        "length_miles": trip["summary"]["length"],
        "shape": trip["legs"][0]["shape"],
        "maneuvers": trip["legs"][0]["maneuvers"],
    }
    for trip in [
        VALHALLA_DENVER_DALLAS_RESPONSE["trip"],
        *(alternate["trip"] for alternate in VALHALLA_DENVER_DALLAS_RESPONSE["alternates"]),
    ]
]

# Real Open-Meteo hourly forecast for 3 points (Denver, near Dodge City, Dallas): 49 hours from
# 2026-12-15T14:00 UTC, trimmed to coordinates, units and hourly values
# (wind, rain, showers, snowfall).
OPEN_METEO_THREE_POINTS = json.loads((FIXTURES_DIR / "open_meteo_three_points.json").read_text())[
    "response"
]

# Real Photon search for "paris" (10 results: France and several US states, one place listed twice),
# trimmed to the properties the client reads.
PHOTON_PARIS = json.loads((FIXTURES_DIR / "photon_paris.json").read_text())["response"]
