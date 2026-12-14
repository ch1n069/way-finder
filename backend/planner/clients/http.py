"""What every upstream client shares: a session, timeouts and the errors callers handle."""

from collections.abc import Callable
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
    return _decoded(service, lambda: session.post(url, json=payload, timeout=TIMEOUT_S))


def get_json(session: requests.Session, service: str, url: str, params: dict[str, str]) -> Any:
    """GET with query parameters and return the decoded body; any failure becomes UpstreamError."""
    return _decoded(service, lambda: session.get(url, params=params, timeout=TIMEOUT_S))


def _decoded(service: str, send: Callable[[], requests.Response]) -> Any:
    try:
        response = send()
    except requests.RequestException as error:
        raise UpstreamError(service, f"request failed: {error}") from error
    try:
        body = response.json()
    except ValueError:
        body = None
    if not response.ok:
        message = f"HTTP {response.status_code}"
        if detail := _error_detail(body):
            message += f": {detail}"
        raise UpstreamError(service, message, response.status_code, body)
    if body is None:
        raise UpstreamError(service, "response is not JSON", response.status_code)
    return body


def _error_detail(body: Any) -> str | None:
    """The service's own explanation, if it gave one.

    Open-Meteo: "reason", Valhalla: "error", Photon: "message".
    """
    if isinstance(body, dict):
        for field in ("reason", "error", "message"):
            if isinstance(body.get(field), str):
                return body[field]
    return None
