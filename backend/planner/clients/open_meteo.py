"""Hourly forecasts from Open-Meteo (https://open-meteo.com/en/docs).

Every point gets one series of hourly `Weather`, starting at the hour of departure. Each point's series is
cached on its own, so a repeat or overlapping trip only fetches the points it has not seen; the rest are
fetched in batches of several points per request.
"""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from itertools import batched
from typing import Any

from django.conf import settings
from django.core.cache import cache

import requests

from planner.clients.http import UpstreamError, get_json
from planner.domain.geo import LatLon
from planner.domain.models import Weather

SERVICE = "Open-Meteo"
BATCH_SIZE = 100
CACHE_SECONDS = 30 * 60
COORD_DECIMALS = 2  # about 1 km: forecasts do not differ below that
# mph and in/hr with the units below. Open-Meteo splits rain: "rain" is from weather fronts, "showers"
# from thunderstorms; the risk table means both. Not "precipitation": it also holds melted snow.
HOURLY_FIELDS = ("wind_speed_10m", "rain", "showers", "snowfall")
HOUR_FORMAT = "%Y-%m-%dT%H:%M"

# One forecast per hour; None where Open-Meteo has no value for that hour.
Series = list[Weather | None]


class OpenMeteoClient:
    def __init__(self, session: requests.Session, base_url: str | None = None):
        self._session = session
        self._url = (base_url or settings.OPEN_METEO_URL).rstrip("/") + "/v1/forecast"

    def hourly_weather(self, points: Sequence[LatLon], start: datetime, hours: int) -> list[Series]:
        """`hours` hourly forecasts for each point, from `start` (rounded down to the hour, in UTC).

        Returns one series per point, in the order given.
        """
        if start.utcoffset() is None:
            raise ValueError("start must include a timezone")
        if hours < 1:
            raise ValueError("need at least one hour")
        start = start.astimezone(UTC).replace(minute=0, second=0, microsecond=0)

        rounded = [(round(lat, COORD_DECIMALS), round(lon, COORD_DECIMALS)) for lat, lon in points]
        keys = {point: _cache_key(point, start, hours) for point in rounded}
        found: dict[str, Series] = cache.get_many(list(keys.values()))
        missing = [point for point in dict.fromkeys(rounded) if keys[point] not in found]

        for batch in batched(missing, BATCH_SIZE):
            fetched = {
                keys[p]: s for p, s in zip(batch, self._fetch(batch, start, hours), strict=True)
            }
            cache.set_many(fetched, CACHE_SECONDS)
            found.update(fetched)
        return [found[keys[point]] for point in rounded]

    def _fetch(self, points: Sequence[LatLon], start: datetime, hours: int) -> list[Series]:
        params = {
            "latitude": ",".join(f"{lat:.{COORD_DECIMALS}f}" for lat, _ in points),
            "longitude": ",".join(f"{lon:.{COORD_DECIMALS}f}" for _, lon in points),
            "hourly": ",".join(HOURLY_FIELDS),
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "timezone": "GMT",
            "start_hour": start.strftime(HOUR_FORMAT),
            "end_hour": (start + timedelta(hours=hours - 1)).strftime(HOUR_FORMAT),
        }
        return parse_forecasts(
            get_json(self._session, SERVICE, self._url, params), len(points), start, hours
        )


def parse_forecasts(body: Any, count: int, start: datetime, hours: int) -> list[Series]:
    """One series per location. Open-Meteo answers several locations with a list, one with an object."""
    locations = body if isinstance(body, list) else [body]
    if len(locations) != count:
        raise UpstreamError(SERVICE, f"expected {count} locations, got {len(locations)}")
    try:
        return [_parse_series(location["hourly"], start, hours) for location in locations]
    except (KeyError, TypeError, ValueError) as error:
        raise UpstreamError(SERVICE, f"unexpected response: {error!r}") from error


def _parse_series(hourly: dict[str, Any], start: datetime, hours: int) -> Series:
    if len(hourly["time"]) != hours or hourly["time"][0] != start.strftime(HOUR_FORMAT):
        raise ValueError(f"forecast does not cover {hours} hours from {start:{HOUR_FORMAT}}")
    columns = [hourly[field] for field in HOURLY_FIELDS]
    return [_weather(*values) for values in zip(*columns, strict=True)]


def _weather(wind: Any, rain: Any, showers: Any, snow: Any) -> Weather | None:
    if None in (wind, rain, showers, snow):
        return None
    return Weather(float(wind), float(rain) + float(showers), float(snow))


def _cache_key(point: LatLon, start: datetime, hours: int) -> str:
    return f"open-meteo:{point[0]:.{COORD_DECIMALS}f},{point[1]:.{COORD_DECIMALS}f}:{start:%Y%m%dT%H}:{hours}"
