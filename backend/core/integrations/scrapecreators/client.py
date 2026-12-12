"""Bounded ScrapeCreators HTTP transport with charge-aware errors."""

import json
import math
from collections.abc import Callable
from dataclasses import dataclass
from http.client import HTTPException
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pydantic import JsonValue

from backend.core.common.types import JsonObject
from backend.core.errors import DomainError
from backend.core.integrations.scrapecreators.errors import (
    PROVIDER_NOT_CONFIGURED,
    QUOTA_EXCEEDED,
    RATE_LIMITED,
    SCHEMA_CHANGED,
    UPSTREAM_TIMEOUT,
    UPSTREAM_UNAVAILABLE,
    ProviderCallError,
)
from backend.core.integrations.scrapecreators.keys import ApiKey
from backend.core.integrations.scrapecreators.requests import ProviderRequest


@dataclass(frozen=True)
class ProviderResponse:
    """Successful vendor response with its accounting metadata."""

    request: ProviderRequest
    key_id: str
    payload: JsonObject
    http_status: int
    latency_ms: int
    credits_charged: int | None
    credits_remaining: int | None

    @property
    def exhausts_key(self) -> bool:
        """Return True when the key reported no credits left after this call."""
        return self.credits_remaining == 0

    @property
    def credits_spent(self) -> int:
        """Return the reported charge, else the endpoint's estimate."""
        if self.credits_charged is None:
            return self.request.endpoint.estimated_credits
        return self.credits_charged


def non_negative_int(value: JsonValue) -> int | None:
    """Return a non-negative JSON integer, or None for anything else."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


class _RefuseRedirects(HTTPRedirectHandler):
    """Surface redirects as HTTP errors so the key is never sent to another host."""

    def redirect_request(self, *args: object, **kwargs: object) -> None:
        """Decline every redirect."""
        return None


class ScrapeCreatorsClient:
    """Thread-safe vendor transport: one GET with the given key, no retries, no key state."""

    BASE_URL = "https://api.scrapecreators.com"
    TIMEOUT_SECONDS = 30.0  # per blocking socket operation; vendor guidance
    MAX_RESPONSE_BYTES = 4 * 1024 * 1024
    STATUS_ERRORS = {
        400: (SCHEMA_CHANGED, "Provider rejected the request parameters."),
        401: (PROVIDER_NOT_CONFIGURED, "Provider rejected the API key."),
        402: (QUOTA_EXCEEDED, "Provider credits or key limit exhausted."),
        403: (PROVIDER_NOT_CONFIGURED, "Provider denied access for this API key."),
        404: (UPSTREAM_UNAVAILABLE, "Provider found no such resource."),
        429: (RATE_LIMITED, "Provider rate limit reached."),
    }

    def __init__(
        self,
        *,
        base_url: str = BASE_URL,
        timeout_seconds: float = TIMEOUT_SECONDS,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        """Validate configuration and construct a client without network I/O."""
        parsed = urlsplit(base_url)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.query
            or timeout_seconds <= 0
            or not math.isfinite(timeout_seconds)
        ):
            raise DomainError("CONFIGURATION_ERROR", "Invalid ScrapeCreators configuration.")
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.opener = build_opener(_RefuseRedirects)
        self._clock = clock

    def send(self, request: ProviderRequest, key: ApiKey) -> ProviderResponse:
        """Perform one GET; raise ProviderCallError classified by whether a charge is possible."""
        query = f"?{urlencode(request.params)}" if request.params else ""
        http_request = Request(
            self.base_url + request.endpoint.path + query,
            headers={"x-api-key": key.secret, "Accept": "application/json"},
            method="GET",
        )
        started = self._clock()
        try:
            with self.opener.open(http_request, timeout=self.timeout_seconds) as response:
                status = response.status
                body = response.read(self.MAX_RESPONSE_BYTES + 1)
        except HTTPError as error:
            with error:
                body = error.read(self.MAX_RESPONSE_BYTES + 1)
            return self._interpret(request, key, error.code, body, self._elapsed(started))
        except URLError as error:
            timed_out = isinstance(error.reason, TimeoutError)
            raise ProviderCallError(
                UPSTREAM_TIMEOUT if timed_out else UPSTREAM_UNAVAILABLE,
                "Provider connection failed before the request was sent.",
                outcome="ERROR",
                key_id=key.key_id,
                latency_ms=self._elapsed(started),
                credits_charged=0,
            ) from error
        except (OSError, HTTPException) as error:
            raise ProviderCallError(
                UPSTREAM_TIMEOUT if isinstance(error, TimeoutError) else UPSTREAM_UNAVAILABLE,
                "Provider call failed; the charge is unknown.",
                outcome="UNKNOWN",
                key_id=key.key_id,
                latency_ms=self._elapsed(started),
            ) from error
        return self._interpret(request, key, status, body, self._elapsed(started))

    def _elapsed(self, started: float) -> int:
        """Return whole milliseconds since ``started``."""
        return max(0, round((self._clock() - started) * 1000))

    def _interpret(
        self, request: ProviderRequest, key: ApiKey, status: int, raw: bytes, latency_ms: int
    ) -> ProviderResponse:
        """Map status and envelope to a response or a ProviderCallError."""
        body = self._json_object(raw)
        fields: JsonObject = body or {}
        charged = non_negative_int(fields.get("credits_charged"))
        remaining = non_negative_int(fields.get(request.endpoint.remaining_field))
        if status >= 400:
            code, message = self.STATUS_ERRORS.get(
                status, (UPSTREAM_UNAVAILABLE, "Provider returned an error.")
            )
            raise ProviderCallError(
                code,
                message,
                outcome="ERROR",
                key_id=key.key_id,
                http_status=status,
                latency_ms=latency_ms,
                credits_charged=0 if charged is None else charged,
                credits_remaining=remaining,
            )
        failure = self._failure(status, body)
        if failure:
            raise ProviderCallError(
                *failure,
                outcome="UNKNOWN" if charged is None else "ERROR",
                key_id=key.key_id,
                http_status=status,
                latency_ms=latency_ms,
                credits_charged=charged,
                credits_remaining=remaining,
            )
        return ProviderResponse(
            request=request,
            key_id=key.key_id,
            payload=fields,
            http_status=status,
            latency_ms=latency_ms,
            credits_charged=charged,
            credits_remaining=remaining,
        )

    def _json_object(self, raw: bytes) -> JsonObject | None:
        """Decode a bounded JSON object body; anything else is None."""
        if len(raw) > self.MAX_RESPONSE_BYTES:
            return None
        try:
            body = json.loads(raw)
        except ValueError:
            return None
        return body if isinstance(body, dict) else None

    @staticmethod
    def _failure(status: int, body: JsonObject | None) -> tuple[str, str] | None:
        """Return the error of a non-4xx response that is not a valid success envelope."""
        if status != 200:
            return UPSTREAM_UNAVAILABLE, "Unexpected provider HTTP status."
        if body is None:
            return UPSTREAM_UNAVAILABLE, "Provider returned non-JSON content."
        if "success" not in body:
            return SCHEMA_CHANGED, "Provider response has no success flag."
        if body["success"] is not True:
            return UPSTREAM_UNAVAILABLE, "Provider reported success=false."
        return None
