"""Recorded upstream responses, so tests never touch the network."""

import json
from pathlib import Path

FIXTURES_DIR = Path(__file__).parent

# Real Valhalla truck routes Denver -> Dallas, trimmed to shape, length and maneuver lengths.
VALHALLA_DENVER_DALLAS = json.loads((FIXTURES_DIR / "valhalla_denver_dallas.json").read_text())[
    "routes"
]
