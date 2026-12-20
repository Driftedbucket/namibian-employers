"""Polite HTTP: one User-Agent, timeouts, size caps, one retry, robots.txt."""
from __future__ import annotations

import json
import logging
import ssl
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import certifi
import requests
import urllib3

log = logging.getLogger("watcher.http")

USER_AGENT = "namibia-job-watcher/1.0 (personal job-alert bot; a few requests every 6 hours)"
MAX_RETRY_WAIT = 30
TRANSIENT_STATUS = {408, 425, 429, 500, 502, 503, 504}


ROOT = Path(__file__).resolve().parent.parent


class _ExtraCaAdapter(requests.adapters.HTTPAdapter):
    """Normal certificate checks, plus one intermediate certificate that a
    misconfigured server fails to send. Verification is never turned off."""

    def __init__(self, certificate: Path):
        self._context = ssl.create_default_context(cafile=certifi.where())
        try:
            self._context.load_verify_locations(certificate)
        except OSError as exc:
            raise FetchError(f"cannot load certificate {certificate.name}") from exc
        super().__init__()

    def init_poolmanager(self, *args: Any, **kwargs: Any) -> None:
        super().init_poolmanager(*args, ssl_context=self._context, **kwargs)

    def cert_verify(self, conn: Any, url: str, verify: Any, cert: Any) -> None:
        conn.cert_reqs = "CERT_REQUIRED"  # the context above already holds the CAs


class FetchError(Exception):
    """A source could not be read. The runner counts it as a failure."""


class TooLarge(FetchError):
    pass


class RobotsDisallowed(FetchError):
    pass


class _Transient(Exception):
    wait: float | None = None  # seconds the server asked us to wait


@dataclass
class Response:
    url: str  # final URL after redirects
    status: int
    headers: dict[str, str]
    content: bytes
    encoding: str | None = None

    @property
    def text(self) -> str:
        for enc in (self.encoding, "utf-8"):
            if enc:
                try:
                    return self.content.decode(enc)
                except (LookupError, UnicodeDecodeError):
                    continue
        return self.content.decode("cp1252", errors="replace")

    def json(self) -> Any:
        try:
            return json.loads(self.content)
        except ValueError as exc:
            raise FetchError(f"expected JSON from {self.url}, got something else") from exc


class HttpClient:
    """One instance per source. Never raises anything but FetchError."""

    def __init__(self, limits: dict[str, Any], *, robots: bool = True, extra_ca: str | None = None):
        self.limits = limits
        self.robots = robots
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en"})
        if extra_ca:
            self.session.mount("https://", _ExtraCaAdapter(ROOT / extra_ca))
        self._robots_cache: dict[str, RobotFileParser | None] = {}
        self._made_request = False

    def get(self, url: str, *, params: dict | None = None, headers: dict | None = None,
            max_bytes: int | None = None) -> Response:
        return self._request("GET", url, params=params, headers=headers, max_bytes=max_bytes)

    def post_json(self, url: str, payload: dict, *, headers: dict | None = None) -> Response:
        # Workday answers HTTP 429 to clients that do not say they accept JSON.
        return self._request("POST", url, json=payload, headers={"Accept": "application/json", **(headers or {})})

    # -- internals ---------------------------------------------------------
    def _request(self, method: str, url: str, *, max_bytes: int | None = None, **kwargs: Any) -> Response:
        if not url.lower().startswith(("http://", "https://")):
            raise FetchError(f"not an http(s) URL: {url[:200]}")
        if self.robots:
            self._check_robots(url)
        if self._made_request:
            time.sleep(self.limits["delay_between_requests"])
        self._made_request = True
        try:
            return self._once(method, url, max_bytes, **kwargs)
        except _Transient as exc:
            log.info("transient error, retrying once: %s", exc)
            time.sleep(self.limits["retry_delay"] if exc.wait is None else exc.wait)
        try:
            return self._once(method, url, max_bytes, **kwargs)
        except _Transient as exc:
            raise FetchError(str(exc)) from exc

    def _once(self, method: str, url: str, max_bytes: int | None, **kwargs: Any) -> Response:
        cap = max_bytes or self.limits["max_page_bytes"]
        deadline = time.monotonic() + self.limits["request_deadline"]
        try:
            with self.session.request(method, url, timeout=self.limits["timeout"], stream=True, **kwargs) as r:
                if r.status_code in TRANSIENT_STATUS:
                    error = _Transient(f"HTTP {r.status_code} from {url}")
                    asked = r.headers.get("Retry-After", "")
                    if asked.isdigit():
                        error.wait = min(int(asked), MAX_RETRY_WAIT)
                    elif r.status_code == 429:
                        error.wait = self.limits["rate_limit_delay"]
                    raise error
                if r.status_code >= 400:
                    raise FetchError(f"HTTP {r.status_code} from {url}")
                body = bytearray()
                while chunk := r.raw.read1(65_536, decode_content=True):  # returns what has arrived
                    body += chunk
                    if len(body) > cap:
                        raise TooLarge(f"more than {cap} bytes at {url}")
                    if time.monotonic() > deadline:
                        raise FetchError(f"response too slow from {url}")
                # requests assumes ISO-8859-1 when a server omits the charset; don't trust that.
                declared = "charset" in r.headers.get("Content-Type", "").lower()
                return Response(r.url, r.status_code, dict(r.headers), bytes(body),
                                r.encoding if declared else None)
        except requests.exceptions.SSLError as exc:
            raise FetchError(f"TLS certificate problem at {url}") from exc
        except (requests.ConnectionError, requests.Timeout, urllib3.exceptions.HTTPError) as exc:
            raise _Transient(f"{type(exc).__name__} at {url}") from exc
        except requests.RequestException as exc:
            raise FetchError(f"{type(exc).__name__} at {url}") from exc
        except ValueError as exc:  # malformed redirect targets and the like
            raise FetchError(f"malformed response or URL at {url}") from exc

    def _check_robots(self, url: str) -> None:
        try:
            parts = urlsplit(url)
        except ValueError as exc:
            raise FetchError(f"malformed URL: {url[:200]}") from exc
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots_cache:
            self._robots_cache[origin] = self._load_robots(origin)
        rules = self._robots_cache[origin]
        if rules is not None and not rules.can_fetch(USER_AGENT, url):
            raise RobotsDisallowed(f"robots.txt disallows {url}")

    def _load_robots(self, origin: str) -> RobotFileParser | None:
        """None means "no usable robots.txt", which is treated as allowed."""
        try:
            r = self._once("GET", f"{origin}/robots.txt", 500_000)
        except (FetchError, _Transient):
            return None
        if "html" in r.headers.get("Content-Type", "").lower():
            return None
        parser = RobotFileParser()
        try:
            parser.parse(r.text.splitlines())
        except ValueError:  # a malformed rule
            return None
        return parser
