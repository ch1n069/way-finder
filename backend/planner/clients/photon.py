"""Place search from Photon (https://photon.komoot.io), a search-as-you-type geocoder over OpenStreetMap.

Search is worldwide. Each result is labelled with its county, state and country, so places that share a
name ("Paris, Lamar, Texas" and "Paris, Île-de-France") can be told apart.
"""

from hashlib import sha256
from typing import Any

from django.conf import settings
from django.core.cache import cache

import requests

from planner.clients.http import UpstreamError, get_json
from planner.domain.models import Place

SERVICE = "Photon"
RESULT_LIMIT = 5
# Photon often lists one place twice (a city and its boundary); ask for more so 5 remain after dropping those.
FETCH_LIMIT = 10
MIN_QUERY_LENGTH = 2
CACHE_SECONDS = 24 * 60 * 60  # place names and coordinates rarely change
LABEL_AREAS = ("city", "county", "state", "country")


class PhotonClient:
    def __init__(self, session: requests.Session, base_url: str | None = None):
        self._session = session
        self._url = (base_url or settings.PHOTON_URL).rstrip("/") + "/api"

    def search(self, query: str) -> list[Place]:
        """Up to 5 places matching `query`, best match first. Cached for a day."""
        query = " ".join(query.split())
        if len(query) < MIN_QUERY_LENGTH:
            return []
        # Hashed: cache keys must not contain spaces, and a query can be any length.
        key = "photon:" + sha256(query.casefold().encode()).hexdigest()
        places = cache.get(key)
        if places is None:
            params = {"q": query, "limit": str(FETCH_LIMIT), "lang": "en"}
            places = parse_places(get_json(self._session, SERVICE, self._url, params))
            cache.set(key, places, CACHE_SECONDS)
        return places


def parse_places(body: Any) -> list[Place]:
    """The first 5 distinct places in a Photon answer (GeoJSON, coordinates as [lon, lat])."""
    places: dict[str, Place] = {}
    try:
        for feature in body["features"]:
            label = _label(feature["properties"])
            if label and label not in places:
                lon, lat = feature["geometry"]["coordinates"]
                places[label] = Place(label, float(lat), float(lon))
    except (KeyError, TypeError, ValueError) as error:
        raise UpstreamError(SERVICE, f"unexpected response: {error!r}") from error
    return list(places.values())[:RESULT_LIMIT]


def _label(properties: dict[str, Any]) -> str:
    """ "Name, house number and street, city, county, state, country", leaving out missing and repeated parts.

    The county tells apart same-named places in one state (Ohio alone has several Jackson Townships).
    """
    address = " ".join(str(properties[k]) for k in ("housenumber", "street") if properties.get(k))
    parts = [properties.get("name"), address, *(properties.get(k) for k in LABEL_AREAS)]
    return ", ".join(dict.fromkeys(str(part) for part in parts if part))
