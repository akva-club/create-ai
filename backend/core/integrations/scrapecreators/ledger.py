"""Persistent credit ledger: reserve before a provider call, finalize after it."""

from collections.abc import Callable
from datetime import datetime
from typing import Protocol
from uuid import UUID

from django.db import connection, transaction
from django.db.models import Sum
from django.utils import timezone

from backend.core.errors import DomainError
from backend.core.integrations.models import ApiCall
from backend.core.integrations.scrapecreators.client import ProviderResponse
from backend.core.integrations.scrapecreators.errors import ProviderCallError
from backend.core.integrations.scrapecreators.keys import KeyPool
from backend.core.integrations.scrapecreators.quota import LedgerRow, QuotaCalculator, QuotaStatus
from backend.core.integrations.scrapecreators.requests import ProviderRequest
from backend.core.projects.models import Project


class ChargeReader(Protocol):
    """Credits charged for one operation."""

    def charged(self, operation_id: UUID) -> int:
        """Return the credits charged for ``operation_id``."""
        ...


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

    def status(self) -> QuotaStatus:
        """Return the current quota over all configured keys."""
        rows = [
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
        return self.calculator.status(rows, self.keys.key_ids)

    def charged(self, operation_id: UUID) -> int:
        """Return the credits known to be charged for one operation."""
        total = ApiCall.objects.filter(operation_id=operation_id).aggregate(total=Sum("charged"))
        return total["total"] or 0

    def reserve(
        self,
        request: ProviderRequest,
        *,
        project: Project | None,
        operation_id: UUID | None,
        key_id: str | None = None,
    ) -> ApiCall:
        """Reserve the request's credits on a key and return the RESERVED row.

        Without ``key_id`` the first active key able to pay is chosen. Raises
        QUOTA_EXCEEDED or PROVIDER_NOT_CONFIGURED when no key can pay. Must not run
        inside an outer transaction that is held across network I/O.
        """
        cost = request.endpoint.estimated_credits
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(%s)", [self.LOCK_ID])
            return ApiCall.objects.create(
                project=project,
                endpoint=request.endpoint.path,
                operation_id=operation_id,
                estimated=cost,
                key_id=key_id or self._payer(cost),
            )

    def succeed(self, call: ApiCall, response: ProviderResponse) -> None:
        """Finalize a successful call; a free endpoint is never charged."""
        charged = response.credits_charged
        if charged is None and call.estimated == 0:
            charged = 0
        self._finalize(
            call,
            status="SUCCESS",
            charged=charged,
            remaining=response.credits_remaining,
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

    def _payer(self, cost: int) -> str:
        """Return the fingerprint of the first active key able to pay ``cost``."""
        active = [key.key_id for key in self.keys.active()]
        if not active:
            raise DomainError(
                self.keys.exhausted_code(), "All provider keys are exhausted or rejected."
            )
        return self.status().payer(active, cost)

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
