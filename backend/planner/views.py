"""JSON endpoints. Each request gets its own upstream session: requests.Session is not thread-safe."""

import json
import logging

from django.http import HttpRequest, JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from planner.api import InvalidInput, parse_query, parse_trip, place_json, trip_plan_json
from planner.clients.http import NoRouteFound, UpstreamError, new_session
from planner.clients.open_meteo import OpenMeteoClient
from planner.clients.photon import PhotonClient
from planner.clients.valhalla import ValhallaClient
from planner.services import plan_trip

logger = logging.getLogger(__name__)


def health(request: HttpRequest) -> JsonResponse:
    return JsonResponse({"status": "ok"})


@require_POST
def plan(request: HttpRequest) -> JsonResponse:
    try:
        body = json.loads(request.body)
    except ValueError:
        return JsonResponse({"errors": {"body": "Expected a JSON object."}}, status=400)
    try:
        trip = parse_trip(body, now=timezone.now())
        with new_session() as session:
            result = plan_trip(trip, ValhallaClient(session), OpenMeteoClient(session))
    except InvalidInput as error:
        return JsonResponse({"errors": error.errors}, status=400)
    except NoRouteFound as error:
        return JsonResponse({"error": str(error)}, status=422)
    except UpstreamError as error:
        return _upstream_failed(error)
    return JsonResponse(trip_plan_json(result))


@require_GET
def geocode(request: HttpRequest) -> JsonResponse:
    try:
        query = parse_query(request.GET.get("q"))
        with new_session() as session:
            places = PhotonClient(session).search(query)
    except InvalidInput as error:
        return JsonResponse({"errors": error.errors}, status=400)
    except UpstreamError as error:
        return _upstream_failed(error)
    return JsonResponse({"places": [place_json(place) for place in places]})


# What users see when an upstream fails; the details go to the log, not to the browser.
UNAVAILABLE = {
    "Valhalla": "The routing service is unavailable right now.",
    "Open-Meteo": "The weather service is unavailable right now.",
    "Photon": "Place search is unavailable right now.",
}


def _upstream_failed(error: UpstreamError) -> JsonResponse:
    logger.warning("upstream failure: %s (status %s)", error, error.status)
    message = UNAVAILABLE.get(error.service, "An outside service is unavailable right now.")
    return JsonResponse({"error": f"{message} Please try again shortly."}, status=502)
