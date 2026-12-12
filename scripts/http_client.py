"""Cookie-aware HTTP transport for checks against an actual application server."""

import json
import math
from dataclasses import dataclass
from email.message import Message
from http.cookiejar import CookieJar
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener

from pydantic import JsonValue


@dataclass(frozen=True)
class HttpDownload:
    """The actual HTTP status, raw response bytes, and response headers."""

    status: int
    content: bytes
    headers: Message


@dataclass(frozen=True)
class HttpResult:
    """The actual HTTP status, parsed JSON object, and response headers."""

    status: int
    body: dict[str, JsonValue]
    headers: Message


class HttpClient:
    """Reuse a real HTTP connection handler and rotated session/CSRF cookies."""

    MAX_RESPONSE_BYTES = 4 * 1024 * 1024

    def __init__(
        self, base_url: str, *, cookies: CookieJar | None = None, timeout_seconds: float = 10
    ) -> None:
        """Configure the target server without opening a connection."""
        self.base_url = base_url.rstrip("/")
        if timeout_seconds <= 0 or not math.isfinite(timeout_seconds):
            raise ValueError("HTTP timeout must be a positive finite duration.")
        self.timeout_seconds = timeout_seconds
        self.cookies = cookies if cookies is not None else CookieJar()
        self.opener = build_opener(HTTPCookieProcessor(self.cookies))

    def request(
        self,
        path: str,
        *,
        method: str = "GET",
        payload: dict[str, JsonValue] | None = None,
        csrf: bool = True,
        headers: dict[str, str] | None = None,
    ) -> HttpResult:
        """Send a bounded HTTP request and preserve error statuses as actual responses."""
        request_headers = dict(headers or {})
        if payload is not None:
            request_headers["Content-Type"] = "application/json"
        if csrf and method not in {"GET", "HEAD"}:
            tokens = [cookie.value for cookie in self.cookies if cookie.name == "csrftoken"]
            if not tokens:
                raise ValueError("Obtain a CSRF cookie before sending an authenticated write.")
            request_headers["X-CSRFToken"] = tokens[0]
        request = Request(
            self.base_url + path,
            data=json.dumps(payload).encode() if payload is not None else None,
            method=method,
            headers=request_headers,
        )
        download = self._open(request, path)
        try:
            body = json.loads(download.content)
        except json.JSONDecodeError as error:
            raise ValueError(f"{path} returned HTTP {download.status} without JSON.") from error
        if not isinstance(body, dict):
            raise ValueError("The API returned a non-object JSON response.")
        return HttpResult(download.status, body, download.headers)

    def download(self, path: str) -> HttpDownload:
        """Send a bounded GET request and return the raw response, such as an export file."""
        return self._open(Request(self.base_url + path, method="GET"), path)

    def _open(self, request: Request, path: str) -> HttpDownload:
        """Send one request; keep error statuses as responses and bound the body size."""
        try:
            response = self.opener.open(request, timeout=self.timeout_seconds)
        except HTTPError as error:
            response = error
        with response:
            content = response.read(self.MAX_RESPONSE_BYTES + 1)
            if len(content) > self.MAX_RESPONSE_BYTES:
                raise ValueError(f"{path} exceeded the HTTP response limit.")
            return HttpDownload(response.status, content, response.headers)
