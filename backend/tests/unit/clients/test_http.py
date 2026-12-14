import pickle

import pytest
import requests

from planner.clients.http import USER_AGENT, UpstreamError, get_json, new_session, post_json
from tests.conftest import StubSession, json_response


def test_returns_the_decoded_body():
    session = StubSession(json_response({"ok": True}))

    assert post_json(session, "Svc", "https://svc/route", {"a": 1}) == {"ok": True}
    assert session.requests[0]["json"] == {"a": 1}
    assert session.requests[0]["timeout"] is not None


def test_error_status_keeps_the_status_and_body():
    session = StubSession(json_response({"error_code": 442}, status=400))

    with pytest.raises(UpstreamError) as raised:
        post_json(session, "Svc", "https://svc/route", {})

    assert raised.value.status == 400
    assert raised.value.body == {"error_code": 442}
    assert str(raised.value) == "Svc: HTTP 400"


def test_get_sends_query_parameters():
    session = StubSession(json_response([1, 2]))

    assert get_json(session, "Svc", "https://svc/forecast", {"latitude": "1"}) == [1, 2]
    assert session.requests[0]["params"] == {"latitude": "1"}


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (
            {"error": True, "reason": "start_hour out of range"},
            "Svc: HTTP 400: start_hour out of range",
        ),
        ({"error_code": 171, "error": "No suitable edges"}, "Svc: HTTP 400: No suitable edges"),
        ({"message": "q parameter is required"}, "Svc: HTTP 400: q parameter is required"),
        ({"error": True}, "Svc: HTTP 400"),
    ],
    ids=["open-meteo-reason", "valhalla-error", "photon-message", "no-detail"],
)
def test_error_message_includes_the_services_explanation(body, message):
    with pytest.raises(UpstreamError) as raised:
        get_json(StubSession(json_response(body, status=400)), "Svc", "https://svc", {})

    assert str(raised.value) == message


def test_html_error_page_still_gives_the_status():
    response = requests.Response()
    response.status_code = 502
    response._content = b"<html>Bad Gateway</html>"

    with pytest.raises(UpstreamError) as raised:
        get_json(StubSession(response), "Svc", "https://svc", {})

    assert str(raised.value) == "Svc: HTTP 502"
    assert raised.value.body is None


def test_network_failure_becomes_upstream_error():
    session = StubSession(requests.ConnectionError("connection refused"))

    with pytest.raises(UpstreamError, match="request failed"):
        post_json(session, "Svc", "https://svc/route", {})


def test_non_json_body_becomes_upstream_error():
    response = requests.Response()
    response.status_code = 200
    response._content = b"<html>maintenance</html>"

    with pytest.raises(UpstreamError, match="not JSON"):
        post_json(StubSession(response), "Svc", "https://svc/route", {})


def test_upstream_error_survives_pickling():
    # The cache pickles values, and Django pickles exceptions in some paths.
    error = pickle.loads(pickle.dumps(UpstreamError("Svc", "HTTP 400", 400, {"error_code": 442})))

    assert (str(error), error.status, error.body) == ("Svc: HTTP 400", 400, {"error_code": 442})


def test_session_identifies_the_app():
    assert new_session().headers["User-Agent"] == USER_AGENT
