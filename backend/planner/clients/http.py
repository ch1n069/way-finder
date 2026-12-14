"""What every upstream client shares: a session, timeouts and the errors callers handle."""

from typing import Any

import requests

USER_AGENT = "truck-routing-take-home/0.1"
TIMEOUT_S = (5, 20)  # (connect, read)


class UpstreamError(Exception):
    """An upstream service failed or answered with something we cannot use."""

    def __init__(self, service: str, message: str, status: int | None = None, body: Any = None):
        super().__init__(service, message, status, body)
        self.service = service
        self.message = message
        self.status = status
        self.body = body

    def __str__(self) -> str:
        return f"{self.service}: {self.message}"


class NoRouteFound(Exception):
    """The trip itself cannot be routed (as opposed to the service failing)."""


def new_session() -> requests.Session:
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    return session


def post_json(session: requests.Session, service: str, url: str, payload: Any) -> Any:
    """POST JSON and return the decoded body; any failure becomes UpstreamError."""
    try:
        response = session.post(url, json=payload, timeout=TIMEOUT_S)
    except requests.RequestException as error:
        raise UpstreamError(service, f"request failed: {error}") from error
    try:
        body = response.json()
    except ValueError:
        body = None
    if not response.ok:
        raise UpstreamError(service, f"HTTP {response.status_code}", response.status_code, body)
    if body is None:
        raise UpstreamError(service, "response is not JSON", response.status_code)
    return body
