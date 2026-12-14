import json
from typing import Any

from django.core.cache import cache

import pytest
import requests


@pytest.fixture(autouse=True)
def empty_cache():
    """Every test starts with nothing cached, so cached upstream answers never leak between tests."""
    cache.clear()
    yield
    cache.clear()


def json_response(body: Any, status: int = 200) -> requests.Response:
    response = requests.Response()
    response.status_code = status
    response._content = json.dumps(body).encode()
    return response


class StubSession:
    """Stands in for requests.Session: returns the given responses in order and records each request.

    A response that is an exception is raised instead, like a network failure.
    """

    def __init__(self, *responses: requests.Response | Exception):
        self._responses = list(responses)
        self.requests: list[dict[str, Any]] = []

    def post(self, url: str, json: Any = None, timeout: Any = None) -> requests.Response:
        self.requests.append({"url": url, "json": json, "timeout": timeout})
        return self._next()

    def get(self, url: str, params: Any = None, timeout: Any = None) -> requests.Response:
        self.requests.append({"url": url, "params": params, "timeout": timeout})
        return self._next()

    def _next(self) -> requests.Response:
        response = self._responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response
