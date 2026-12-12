"""Regression checks for the headers the HTTP check client sends."""

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.cookiejar import Cookie, CookieJar
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from django.test import SimpleTestCase

from scripts.http_client import HttpClient


class RecordingHandler(BaseHTTPRequestHandler):
    """Record each request's method and lowercased headers; answer with an empty object."""

    seen: list[tuple[str, dict[str, str]]] = []

    def answer(self) -> None:
        """Record the request and reply with ``{}``."""
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        self.seen.append((self.command, {k.lower(): v for k, v in self.headers.items()}))
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b"{}")

    do_GET = answer
    do_POST = answer
    do_DELETE = answer

    def log_message(self, format: str, *args: object) -> None:
        """Keep test output quiet."""


@contextmanager
def recording_server() -> Iterator[str]:
    """Serve RecordingHandler on a loopback port and yield its base URL."""
    RecordingHandler.seen = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), RecordingHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()


def csrf_jar() -> CookieJar:
    """Return a cookie jar holding one loopback CSRF cookie."""
    jar = CookieJar()
    jar.set_cookie(
        Cookie(
            0,
            "csrftoken",
            "token",
            None,
            False,
            "127.0.0.1",
            False,
            False,
            "/",
            True,
            False,
            None,
            False,
            None,
            None,
            {},
        )
    )
    return jar


class HttpClientHeaderTests(SimpleTestCase):
    """Writes carry the browser Origin that HTTPS CSRF checks require; reads do not."""

    def test_writes_send_origin_and_csrf_reads_send_neither(self) -> None:
        """JSON writes, uploads and deletes send Origin and the token; a GET sends neither."""
        with recording_server() as base_url:
            client = HttpClient(base_url, cookies=csrf_jar())
            client.request("/read")
            client.request("/write", method="POST", payload={})
            client.request("/delete", method="DELETE")
            client.upload(
                "/upload", field="file", filename="a.wav", content=b"x", content_type="audio/wav"
            )
        (_, read), *writes = RecordingHandler.seen
        self.assertNotIn("origin", read)
        self.assertNotIn("x-csrftoken", read)
        self.assertEqual(len(writes), 3)
        for method, headers in writes:
            with self.subTest(method=method):
                self.assertEqual(headers["origin"], base_url)
                self.assertEqual(headers["x-csrftoken"], "token")

    def test_write_without_csrf_still_sends_origin(self) -> None:
        """A write that skips the token keeps Origin, so CSRF failure is the only cause."""
        with recording_server() as base_url:
            HttpClient(base_url).request("/write", method="POST", payload={}, csrf=False)
        _, headers = RecordingHandler.seen[0]
        self.assertEqual(headers["origin"], base_url)
        self.assertNotIn("x-csrftoken", headers)
