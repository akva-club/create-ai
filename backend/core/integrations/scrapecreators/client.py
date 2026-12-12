"""Bounded ScrapeCreators HTTP transport with API key rotation and charge-aware errors."""

import hashlib
import json
import math
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from http.client import HTTPException
from time import monotonic
from typing import Literal
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pydantic import JsonValue

from backend.core.common.types import JsonObject
from backend.core.errors import DomainError
from backend.core.integrations.scrapecreators.requests import ProviderRequest

PROVIDER_NOT_CONFIGURED = "PROVIDER_NOT_CONFIGURED"
QUOTA_EXCEEDED = "QUOTA_EXCEEDED"
RATE_LIMITED = "RATE_LIMITED"
UPSTREAM_TIMEOUT = "UPSTREAM_TIMEOUT"
UPSTREAM_UNAVAILABLE = "UPSTREAM_UNAVAILABLE"
SCHEMA_CHANGED = "SCHEMA_CHANGED"

type CallOutcome = Literal["ERROR", "UNKNOWN"]


@dataclass(frozen=True)
class ApiKey:
    """Provider key. Only ``key_id`` (a fingerprint) may be stored or logged."""

    secret: str = field(repr=False)

    @property
    def key_id(self) -> str:
        """Return a stable 12-character fingerprint of the key."""
        return hashlib.sha256(self.secret.encode()).hexdigest()[:12]


class KeyPool:
    """Ordered provider keys; a key leaves rotation once it is out of credits or rejected."""

    def __init__(self, secrets: Iterable[str]) -> None:
        """Keep unique non-blank keys in order; raise PROVIDER_NOT_CONFIGURED when none remain."""
        keys: dict[str, ApiKey] = {}
        for secret in secrets:
            if secret.strip():
                keys.setdefault(secret.strip(), ApiKey(secret.strip()))
        if not keys:
            raise DomainError(PROVIDER_NOT_CONFIGURED, "No ScrapeCreators API key is configured.")
        self._keys = tuple(keys.values())
        self._retired: dict[str, str] = {}
        self._lock = threading.Lock()

    @property
    def key_ids(self) -> tuple[str, ...]:
        """Return the fingerprints of all keys in rotation order."""
        return tuple(key.key_id for key in self._keys)

    def key(self, key_id: str) -> ApiKey:
        """Return the key with this fingerprint; raise ValueError when it is unknown."""
        for key in self._keys:
            if key.key_id == key_id:
                return key
        raise ValueError(f"unknown provider key id {key_id!r}")

    def active(self) -> ApiKey | None:
        """Return the first key still in rotation, or None when every key is retired."""
        with self._lock:
            return next((k for k in self._keys if k.key_id not in self._retired), None)

    def retire(self, key_id: str, code: str = QUOTA_EXCEEDED) -> None:
        """Take a key out of rotation, remembering the first reason."""
        with self._lock:
            self._retired.setdefault(key_id, code)

    def retired(self) -> dict[str, str]:
        """Return retired key fingerprints mapped to the reason code."""
        with self._lock:
            return dict(self._retired)

    def exhausted_code(self) -> str:
        """Return QUOTA_EXCEEDED if any key ran out of credits, else PROVIDER_NOT_CONFIGURED."""
        return (
            QUOTA_EXCEEDED if QUOTA_EXCEEDED in self.retired().values() else PROVIDER_NOT_CONFIGURED
        )


@dataclass(frozen=True)
class ProviderResponse:
    """Successful vendor response with its accounting metadata."""

    request: ProviderRequest
    payload: JsonObject
    http_status: int
    latency_ms: int
    credits_charged: int | None
    credits_remaining: int | None
    key_id: str = ""
    skipped_keys: tuple[str, ...] = ()


class ProviderCallError(DomainError):
    """Failed call. ERROR: charge known or request never sent. UNKNOWN: may be charged."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        outcome: CallOutcome,
        http_status: int | None = None,
        latency_ms: int | None = None,
        credits_charged: int | None = None,
        credits_remaining: int | None = None,
        key_id: str | None = None,
        skipped_keys: tuple[str, ...] = (),
    ) -> None:
        """Record the public error and the accounting facts of the failed call."""
        super().__init__(code, message)
        self.outcome = outcome
        self.http_status = http_status
        self.latency_ms = latency_ms
        self.credits_charged = credits_charged
        self.credits_remaining = credits_remaining
        self.key_id = key_id
        self.skipped_keys = skipped_keys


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
    """Thread-safe vendor client. No pagination and no retries except key rotation.

    A key that answers 401/402/403 (never charged) or reports zero credits left is
    retired and the request moves to the next key. Ambiguous failures never rotate.
    """

    BASE_URL = "https://api.scrapecreators.com"
    TIMEOUT_SECONDS = 18.0
    MAX_RESPONSE_BYTES = 4 * 1024 * 1024
    ROTATE_STATUSES = frozenset({401, 402, 403})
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
        keys: KeyPool,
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
        self.keys = keys
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.opener = build_opener(_RefuseRedirects)
        self._clock = clock

    def get(self, request: ProviderRequest, *, key_id: str | None = None) -> ProviderResponse:
        """Send with the first active key, rotating on key errors; ``key_id`` pins one key.

        Raises ProviderCallError. When every key is retired the last key error is raised
        with code QUOTA_EXCEEDED or PROVIDER_NOT_CONFIGURED.
        """
        if key_id is not None:
            return self._attempt(request, self.keys.key(key_id))
        skipped: list[str] = []
        last_error: ProviderCallError | None = None
        while key := self.keys.active():
            try:
                response = self._attempt(request, key)
            except ProviderCallError as error:
                error.skipped_keys = tuple(skipped)
                if error.http_status not in self.ROTATE_STATUSES:
                    raise
                skipped.append(key.key_id)
                last_error = error
                continue
            return replace(response, skipped_keys=tuple(skipped))
        if last_error is not None:
            last_error.code = self.keys.exhausted_code()
            raise last_error
        raise ProviderCallError(
            self.keys.exhausted_code(),
            "All provider keys are exhausted or rejected.",
            outcome="ERROR",
            credits_charged=0,
        )

    def _attempt(self, request: ProviderRequest, key: ApiKey) -> ProviderResponse:
        """Send once with one key and update its rotation state."""
        try:
            response = self._send(request, key)
        except ProviderCallError as error:
            error.key_id = key.key_id
            if error.http_status in self.ROTATE_STATUSES:
                self.keys.retire(key.key_id, error.code)
            raise
        if response.credits_remaining == 0:
            self.keys.retire(key.key_id)
        return replace(response, key_id=key.key_id)

    def _send(self, request: ProviderRequest, key: ApiKey) -> ProviderResponse:
        """Perform one GET and classify transport failures by whether a charge is possible."""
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
            return self._interpret(request, error.code, body, self._elapsed(started))
        except URLError as error:
            timed_out = isinstance(error.reason, TimeoutError)
            raise ProviderCallError(
                UPSTREAM_TIMEOUT if timed_out else UPSTREAM_UNAVAILABLE,
                "Provider connection failed before the request was sent.",
                outcome="ERROR",
                latency_ms=self._elapsed(started),
                credits_charged=0,
            ) from error
        except (OSError, HTTPException) as error:
            raise ProviderCallError(
                UPSTREAM_TIMEOUT if isinstance(error, TimeoutError) else UPSTREAM_UNAVAILABLE,
                "Provider call failed; the charge is unknown.",
                outcome="UNKNOWN",
                latency_ms=self._elapsed(started),
            ) from error
        return self._interpret(request, status, body, self._elapsed(started))

    def _elapsed(self, started: float) -> int:
        """Return whole milliseconds since ``started``."""
        return max(0, round((self._clock() - started) * 1000))

    def _interpret(
        self, request: ProviderRequest, status: int, raw: bytes, latency_ms: int
    ) -> ProviderResponse:
        """Map status and envelope to a response or a ProviderCallError."""
        body = self._json_object(raw)
        fields: JsonObject = body or {}
        charged = non_negative_int(fields.get("credits_charged"))
        remaining = non_negative_int(fields.get("credits_remaining"))
        if status >= 400:
            code, message = self.STATUS_ERRORS.get(
                status, (UPSTREAM_UNAVAILABLE, "Provider returned an error.")
            )
            raise ProviderCallError(
                code,
                message,
                outcome="ERROR",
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
                http_status=status,
                latency_ms=latency_ms,
                credits_charged=charged,
                credits_remaining=remaining,
            )
        return ProviderResponse(
            request=request,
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
