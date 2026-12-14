import gzip
import json
from datetime import UTC, datetime, timedelta

import pytest

from planner import views
from planner.clients.http import NoRouteFound, UpstreamError
from planner.clients.photon import parse_places
from planner.clients.valhalla import parse_routes
from tests.fakes import FakeWeather
from tests.fixtures import PHOTON_PARIS, VALHALLA_DENVER_DALLAS_RESPONSE

DENVER_DALLAS = parse_routes(VALHALLA_DENVER_DALLAS_RESPONSE)


def trip_body(**changes):
    body = {
        "origin": {"lat": 39.74, "lon": -104.99},
        "destination": {"lat": 32.78, "lon": -96.8},
        "departure": (datetime.now(UTC) + timedelta(hours=2)).isoformat(),
        "load_lb": 40_000,
        "interval_miles": 25,
    }
    return body | changes


def post_plan(client, body, **headers):
    data = body if isinstance(body, str) else json.dumps(body)
    return client.post("/api/trips/plan", data, content_type="application/json", headers=headers)


@pytest.fixture
def upstream(monkeypatch):
    """Valhalla answers with the recorded Denver -> Dallas routes; the weather is calm everywhere.

    Set `upstream.routing_error` or `upstream.weather_error` to make that service fail instead.
    """

    class Upstream:
        routing_error = None
        weather_error = None

    state = Upstream()

    class Routing:
        def __init__(self, session):
            pass

        def fetch_routes(self, origin, destination, load_lb):
            if state.routing_error:
                raise state.routing_error
            return DENVER_DALLAS

    class Weather(FakeWeather):
        def __init__(self, session):
            super().__init__()

        def hourly_weather(self, points, start, hours):
            if state.weather_error:
                raise state.weather_error
            return super().hourly_weather(points, start, hours)

    monkeypatch.setattr(views, "ValhallaClient", Routing)
    monkeypatch.setattr(views, "OpenMeteoClient", Weather)
    return state


class TestPlan:
    def test_plans_a_trip(self, client, upstream):
        response = post_plan(client, trip_body())

        assert response.status_code == 200
        body = response.json()
        assert [route["id"] for route in body["routes"]] == ["A", "B", "C"]
        assert body["recommendation"]["route_id"] == "B"  # calm everywhere: the fastest wins
        assert sorted(body["ranking"]) == ["A", "B", "C"]
        assert len(body["heatmap"]["cells"]) == 171
        assert all(len(cell["risk"]) == 49 for cell in body["heatmap"]["cells"])

    def test_invalid_fields_are_400_with_a_message_each(self, client, upstream):
        response = post_plan(client, trip_body(load_lb=-1, interval_miles=20))

        assert response.status_code == 400
        assert set(response.json()["errors"]) == {"load_lb", "interval_miles"}

    @pytest.mark.parametrize("data", ["not json", "", "[1, 2]"])
    def test_a_body_that_is_not_a_json_object_is_400(self, client, upstream, data):
        response = post_plan(client, data)

        assert response.status_code == 400
        assert response.json() == {"errors": {"body": "Expected a JSON object."}}

    def test_no_route_is_422_with_the_reason(self, client, upstream):
        upstream.routing_error = NoRouteFound("No road route connects the origin and destination.")

        response = post_plan(client, trip_body())

        assert response.status_code == 422
        assert response.json() == {"error": "No road route connects the origin and destination."}

    @pytest.mark.parametrize(
        ("failing", "service", "message"),
        [
            ("routing_error", "Valhalla", "The routing service is unavailable right now."),
            ("weather_error", "Open-Meteo", "The weather service is unavailable right now."),
        ],
    )
    def test_an_upstream_failure_is_502_with_a_plain_message(
        self, client, upstream, caplog, failing, service, message
    ):
        setattr(upstream, failing, UpstreamError(service, "HTTP 429: limit exceeded"))

        response = post_plan(client, trip_body())

        assert response.status_code == 502
        assert response.json() == {"error": f"{message} Please try again shortly."}
        assert f"{service}: HTTP 429: limit exceeded" in caplog.text  # details stay in the log

    def test_only_post_is_allowed(self, client, upstream):
        assert client.get("/api/trips/plan").status_code == 405

    def test_the_frontend_can_post_from_its_own_origin(self, client, upstream):
        response = post_plan(client, trip_body(), origin="http://localhost:5173")

        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == "http://localhost:5173"

    def test_response_is_gzipped_when_the_browser_accepts_it(self, client, upstream):
        response = post_plan(client, trip_body(), accept_encoding="gzip")

        assert response.headers["content-encoding"] == "gzip"
        unzipped = gzip.decompress(response.content)
        assert len(response.content) < len(unzipped) / 3
        assert json.loads(unzipped)["recommendation"]["route_id"] == "B"


@pytest.fixture
def photon(monkeypatch):
    state = {"error": None, "queries": []}

    class Photon:
        def __init__(self, session):
            pass

        def search(self, query):
            state["queries"].append(query)
            if state["error"]:
                raise state["error"]
            return parse_places(PHOTON_PARIS)

    monkeypatch.setattr(views, "PhotonClient", Photon)
    return state


class TestGeocode:
    def test_returns_places(self, client, photon):
        response = client.get("/api/geocode", {"q": "paris"})

        assert response.status_code == 200
        places = response.json()["places"]
        assert len(places) == 5
        assert places[1] == {
            "label": "Paris, Lamar, Texas, United States",
            "lat": 33.6617962,
            "lon": -95.555513,
        }
        assert photon["queries"] == ["paris"]

    @pytest.mark.parametrize("params", [{}, {"q": "x" * 201}])
    def test_missing_or_too_long_text_is_400(self, client, photon, params):
        response = client.get("/api/geocode", params)

        assert response.status_code == 400
        assert list(response.json()["errors"]) == ["q"]
        assert photon["queries"] == []

    def test_photon_failure_is_502(self, client, photon):
        photon["error"] = UpstreamError("Photon", "HTTP 503")

        response = client.get("/api/geocode", {"q": "paris"})

        assert response.status_code == 502
        assert response.json() == {
            "error": "Place search is unavailable right now. Please try again shortly."
        }

    def test_only_get_is_allowed(self, client, photon):
        assert client.post("/api/geocode").status_code == 405
