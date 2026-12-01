import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from inboxlink.store import MemoryStore  # noqa: E402


class FakeResponse:
    def __init__(self, status=200, payload=None, text=""):
        self.status_code = status
        self._payload = payload if payload is not None else {}
        self.text = text
        self.content = b"x" if payload is not None else b""

    def json(self):
        return self._payload


class FakeSession:
    """Routes GET/POST calls to canned responses by URL substring."""

    def __init__(self, routes=None):
        self.routes = routes or {}
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        for key in sorted(self.routes, key=len, reverse=True):
            if key in url:
                r = self.routes[key]
                return r(url, kwargs) if callable(r) else r
        return FakeResponse(404, {}, "not found")

    def post(self, url, **kwargs):
        return self.request("POST", url, **kwargs)


@pytest.fixture
def store():
    return MemoryStore()


@pytest.fixture
def no_sleep(monkeypatch):
    monkeypatch.setattr("inboxlink.base.time.sleep", lambda s: None)
