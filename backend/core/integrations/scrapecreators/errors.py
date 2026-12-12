"""Provider error codes and the failed-call error with its accounting facts."""

from typing import Literal

from backend.core.errors import DomainError

PROVIDER_NOT_CONFIGURED = "PROVIDER_NOT_CONFIGURED"
QUOTA_EXCEEDED = "QUOTA_EXCEEDED"
RATE_LIMITED = "RATE_LIMITED"
UPSTREAM_TIMEOUT = "UPSTREAM_TIMEOUT"
UPSTREAM_UNAVAILABLE = "UPSTREAM_UNAVAILABLE"
SCHEMA_CHANGED = "SCHEMA_CHANGED"
ACCOUNT_PRIVATE = "ACCOUNT_PRIVATE"

type CallOutcome = Literal["ERROR", "UNKNOWN"]


class ProviderCallError(DomainError):
    """Failed call. ERROR: charge known or request never sent. UNKNOWN: may be charged."""

    KEY_REJECTION_STATUSES = frozenset({401, 402, 403})

    def __init__(
        self,
        code: str,
        message: str,
        *,
        outcome: CallOutcome,
        key_id: str,
        http_status: int | None = None,
        latency_ms: int | None = None,
        credits_charged: int | None = None,
        credits_remaining: int | None = None,
    ) -> None:
        """Record the public error and the accounting facts of the failed call."""
        super().__init__(code, message)
        self.outcome = outcome
        self.key_id = key_id
        self.http_status = http_status
        self.latency_ms = latency_ms
        self.credits_charged = credits_charged
        self.credits_remaining = credits_remaining

    @property
    def rejects_key(self) -> bool:
        """Return True when the vendor refused the key itself (never charged)."""
        return self.http_status in self.KEY_REJECTION_STATUSES
