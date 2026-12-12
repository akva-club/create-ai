"""Persistent credit ledger: reserve before a provider call, finalize after it."""

from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from django.db import connection, transaction
from django.utils import timezone

from backend.core.errors import DomainError
from backend.core.integrations.models import ApiCall
from backend.core.integrations.scrapecreators.client import (
    QUOTA_EXCEEDED,
    ApiKey,
    KeyPool,
    ProviderCallError,
    ProviderResponse,
)
from backend.core.integrations.scrapecreators.quota import LedgerRow, QuotaCalculator, QuotaStatus
from backend.core.integrations.scrapecreators.requests import ProviderRequest
from backend.core.projects.models import Project


class CreditLedger:
    """Serialize reservations under a transaction-scoped lock; never span a network call.

    Every provider call gets one ApiCall row: RESERVED before sending, then SUCCESS,
    ERROR or UNKNOWN. UNKNOWN keeps its estimate reserved until manual reconciliation.
    """

    LOCK_ID = 7_340_201  # pg_advisory_xact_lock key of the global quota lock

    def __init__(
        self,
        keys: KeyPool,
        calculator: QuotaCalculator,
        clock: Callable[[], datetime] = timezone.now,
    ) -> None:
        """Bind the key pool, the spending policy and the clock."""
        self.keys = keys
        self.calculator = calculator
        self._clock = clock

    def rows(self) -> list[LedgerRow]:
        """Return every ledger row in creation order."""
        return [
            LedgerRow(
                endpoint=call.endpoint,
                estimated=call.estimated,
                charged=call.charged,
                remaining=call.remaining,
                status=call.status,
                key_id=call.key_id,
            )
            for call in ApiCall.objects.order_by("created_at", "id")
        ]

    def status(self) -> QuotaStatus:
        """Return the current quota over all configured keys."""
        return self.calculator.status(self.rows(), self.keys.key_ids)

    def reserve(
        self,
        request: ProviderRequest,
        *,
        project: Project | None,
        operation_id: UUID | None,
        key: ApiKey | None = None,
    ) -> ApiCall:
        """Reserve the request's credits on a key and return the RESERVED row.

        Without ``key`` the first active key whose known remaining credits cover the
        cost is chosen. Raises QUOTA_EXCEEDED or PROVIDER_NOT_CONFIGURED when no key can
        pay. Must not run inside an outer transaction that is held across network I/O.
        """
        cost = request.endpoint.estimated_credits
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(%s)", [self.LOCK_ID])
            chosen = key or self._paying_key(self.status(), cost)
            return ApiCall.objects.create(
                project=project,
                endpoint=request.endpoint.path,
                operation_id=operation_id,
                estimated=cost,
                key_id=chosen.key_id,
            )

    def _paying_key(self, status: QuotaStatus, cost: int) -> ApiKey:
        """Return the first active key able to pay ``cost`` within the spending policy."""
        active = self.keys.active()
        if not active:
            raise DomainError(
                self.keys.exhausted_code(), "All provider keys are exhausted or rejected."
            )
        known = [status.remaining_by_key.get(key.key_id) for key in active]
        if all(remaining is None for remaining in known):
            raise DomainError(
                QUOTA_EXCEEDED, "Provider credit balance is unknown; run the balance check first."
            )
        if not status.can_spend(cost):
            raise DomainError(QUOTA_EXCEEDED, "Not enough provider credits for this request.")
        for key, remaining in zip(active, known, strict=True):
            if remaining is not None and remaining >= cost:
                return key
        raise DomainError(QUOTA_EXCEEDED, "No provider key has enough credits for this request.")

    def succeed(
        self, call: ApiCall, response: ProviderResponse, *, remaining: int | None = None
    ) -> None:
        """Finalize a successful call; ``remaining`` overrides the reported balance."""
        charged = response.credits_charged
        if charged is None and call.estimated == 0:
            charged = 0
        self._finalize(
            call,
            status="SUCCESS",
            charged=charged,
            remaining=response.credits_remaining if remaining is None else remaining,
            latency_ms=response.latency_ms,
            error_code="",
        )

    def fail(self, call: ApiCall, error: ProviderCallError) -> None:
        """Finalize a failed call as ERROR or UNKNOWN with its known charge."""
        self._finalize(
            call,
            status=error.outcome,
            charged=error.credits_charged,
            remaining=error.credits_remaining,
            latency_ms=error.latency_ms,
            error_code=error.code,
        )

    def _finalize(
        self,
        call: ApiCall,
        *,
        status: str,
        charged: int | None,
        remaining: int | None,
        latency_ms: int | None,
        error_code: str,
    ) -> None:
        """Write the outcome of a reserved row in one short transaction."""
        with transaction.atomic():
            ApiCall.objects.filter(pk=call.pk, status="RESERVED").update(
                status=status,
                charged=charged,
                remaining=remaining,
                latency_ms=latency_ms,
                error_code=error_code,
                finished_at=self._clock(),
            )
