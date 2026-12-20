"""HttpClient against a real server on localhost."""
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from watcher.httpclient import FetchError, HttpClient, RobotsDisallowed, TooLarge


@pytest.fixture
def server():
    hits = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(self.headers["Accept"].encode())

        def do_GET(self):
            hits.append(self.path)
            status, body = 200, b"ok"
            if self.path == "/robots.txt":
                body = b"User-agent: *\nDisallow: /private\n"
            elif self.path == "/flaky" and hits.count("/flaky") == 1 or self.path == "/down":
                status = 503
            elif self.path == "/limited" and hits.count("/limited") == 1:
                status = 429
            elif self.path == "/missing":
                status = 404
            elif self.path == "/big":
                body = b"x" * 50_000
            elif self.path == "/latin":
                body = "caf\u00e9".encode("utf-8")
            self.send_response(status)
            if self.path == "/limited":
                self.send_header("Retry-After", "1")
            self.send_header("Content-Type", "text/plain" if self.path == "/robots.txt" else "text/html")
            self.end_headers()
            if self.path == "/drip":
                for _ in range(50):
                    self.wfile.write(b"x" * 20_000)
                    self.wfile.flush()
                    time.sleep(0.05)
            else:
                self.wfile.write(body)

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}", hits
    httpd.shutdown()


@pytest.fixture
def client(cfg):
    return HttpClient(cfg["limits"])


def test_retries_once_on_transient_errors(server, client):
    base, hits = server
    assert client.get(base + "/flaky").text == "ok"
    with pytest.raises(FetchError, match="503"):
        client.get(base + "/down")
    assert hits.count("/flaky") == 2 and hits.count("/down") == 2


def test_client_errors_are_not_retried(server, client):
    base, hits = server
    with pytest.raises(FetchError, match="404"):
        client.get(base + "/missing")
    assert hits.count("/missing") == 1


def test_robots_is_respected_and_fetched_once(server, client, cfg):
    base, hits = server
    with pytest.raises(RobotsDisallowed):
        client.get(base + "/private/jobs")
    client.get(base + "/jobs")
    assert hits.count("/robots.txt") == 1 and "/private/jobs" not in hits
    assert HttpClient(cfg["limits"], robots=False).get(base + "/private/jobs").text == "ok"


def test_size_and_time_caps(server, client):
    base, _ = server
    with pytest.raises(TooLarge):
        client.get(base + "/big", max_bytes=1000)
    client.limits = {**client.limits, "request_deadline": 0.2}
    with pytest.raises(FetchError, match="too slow"):
        client.get(base + "/drip")


def test_undeclared_charset_is_read_as_utf8(server, client):
    assert client.get(server[0] + "/latin").text == "caf\u00e9"


@pytest.mark.parametrize("url", ["file:///etc/passwd", "mailto:a@b.c", "http://[bad", "http://"])
def test_bad_urls_are_fetch_errors(client, url):
    with pytest.raises(FetchError):
        client.get(url)


def test_waits_as_long_as_the_server_asks(server, client):
    started = time.monotonic()
    assert client.get(server[0] + "/limited").text == "ok"
    assert time.monotonic() - started >= 1


def test_json_posts_say_that_they_accept_json(server, client):
    assert client.post_json(server[0] + "/api", {}).text == "application/json"
