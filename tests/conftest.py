"""Shared test helpers. No test may touch the network."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fetchers import FetchContext  # noqa: E402
from watcher.config import DEFAULT_LIMITS, load_config  # noqa: E402
from watcher.httpclient import FetchError, Response  # noqa: E402
from watcher.models import Source  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"
FAST = {"delay_between_sources": 0, "delay_between_requests": 0, "retry_delay": 0, "rate_limit_delay": 0}


class FakeHttp:
    """Answers from a dict: URL -> bytes | str | dict | Exception, or a callable(url, params)."""

    def __init__(self, routes):
        self.routes = routes
        self.calls: list[tuple[str, str, dict | None]] = []

    def _answer(self, method, url, data):
        self.calls.append((method, url, data))
        body = self.routes(url, data) if callable(self.routes) else self.routes.get(url)
        if body is None:
            raise FetchError(f"HTTP 404 from {url}")
        if isinstance(body, Exception):
            raise body
        if isinstance(body, Response):
            return body
        if isinstance(body, (dict, list)):
            body = json.dumps(body)
        if isinstance(body, str):
            body = body.encode("utf-8")
        return Response(url, 200, {}, body, "utf-8")

    def get(self, url, *, params=None, headers=None, max_bytes=None):
        return self._answer("GET", url, params)

    def post_json(self, url, payload, *, headers=None):
        return self._answer("POST", url, payload)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    import socket

    real = socket.socket.connect

    def guard(self, address):
        if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1"):
            raise AssertionError(f"test tried to reach {address}")
        return real(self, address)

    monkeypatch.setattr(socket.socket, "connect", guard)


@pytest.fixture
def cfg():
    config = load_config(ROOT / "config.yaml")
    config["limits"] = {**DEFAULT_LIMITS, **FAST}
    return config


@pytest.fixture
def make_ctx(cfg):
    def make(routes) -> FetchContext:
        return FetchContext(http=FakeHttp(routes), limits=cfg["limits"])
    return make


@pytest.fixture
def make_source():
    def make(id="src", type="fake", **kw) -> Source:
        known = {k: kw.pop(k) for k in ("name", "url", "fit", "financial", "enabled", "sector") if k in kw}
        known.setdefault("name", id.title())
        known.setdefault("url", "https://example.test/jobs")
        return Source(id=id, type=type, options=kw, **known)
    return make


def fixture_bytes(*parts: str) -> bytes:
    return FIXTURES.joinpath(*parts).read_bytes()
