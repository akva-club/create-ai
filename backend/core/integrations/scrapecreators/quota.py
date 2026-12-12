"""Conservative spendable provider credits computed from ledger rows."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal, Protocol

from backend.core.common.types import JsonObject
from backend.core.errors import DomainError
from backend.core.integrations.scrapecreators.errors import QUOTA_EXCEEDED
from backend.core.integrations.scrapecreators.requests import Endpoints

type LedgerStatus = Literal["RESERVED", "SUCCESS", "ERROR", "UNKNOWN"]


@dataclass(frozen=True)
class LedgerRow:
    """One ledger row in creation order. Balance rows have estimated == charged == 0."""

    endpoint: str
    estimated: int
    charged: int | None
    remaining: int | None
    status: LedgerStatus
    key_id: str

    @property
    def is_balance(self) -> bool:
        """Return True for a credit balance row."""
        return self.endpoint == Endpoints.CREDIT_BALANCE.path

    @property
    def unresolved(self) -> bool:
        """Return True for a paid row whose charge is still unknown."""
        return (
            not self.is_balance and self.status in ("RESERVED", "UNKNOWN") and self.charged is None
        )

    @property
    def committed(self) -> int:
        """Return the known charge, else the reserved estimate."""
        return self.charged if self.charged is not None else self.estimated


@dataclass(frozen=True)
class QuotaStatus:
    """Spending state; ``remaining_by_key`` is internal and not part of the DTO."""

    credits_charged: int
    credits_committed: int
    credits_remaining: int | None
    spend_limit: int
    credit_reserve: int
    available_to_spend: int
    unresolved_calls: int
    remaining_by_key: Mapping[str, int | None] = field(default_factory=dict)

    def can_spend(self, credits: int) -> bool:
        """Return True when ``credits`` fit into the available amount."""
        return credits <= self.available_to_spend

    def require(self, credits: int) -> None:
        """Raise QUOTA_EXCEEDED unless an operation's upper credit bound is spendable."""
        if not self.can_spend(credits):
            raise DomainError(
                QUOTA_EXCEEDED, f"This operation may need up to {credits} provider credits."
            )

    def payer(self, key_ids: Sequence[str], cost: int) -> str:
        """Return the first of ``key_ids`` able to pay ``cost``; raise QUOTA_EXCEEDED otherwise."""
        remaining = [(key_id, self.remaining_by_key.get(key_id)) for key_id in key_ids]
        if all(credits is None for _, credits in remaining):
            raise DomainError(
                QUOTA_EXCEEDED, "Provider credit balance is unknown; run the balance check first."
            )
        if not self.can_spend(cost):
            raise DomainError(QUOTA_EXCEEDED, "Not enough provider credits for this request.")
        for key_id, credits in remaining:
            if credits is not None and credits >= cost:
                return key_id
        raise DomainError(QUOTA_EXCEEDED, "No provider key has enough credits for this request.")

    def to_dto(self) -> JsonObject:
        """Return the public quota fields."""
        return {
            "creditsCharged": self.credits_charged,
            "creditsCommitted": self.credits_committed,
            "creditsRemaining": self.credits_remaining,
            "spendLimit": self.spend_limit,
            "creditReserve": self.credit_reserve,
            "availableToSpend": self.available_to_spend,
            "unresolvedCalls": self.unresolved_calls,
        }


class QuotaReader(Protocol):
    """Spendable provider credits."""

    def status(self) -> QuotaStatus:
        """Return the current quota."""
        ...


class QuotaCalculator:
    """Conservative spendable credits from the ledger, summed over provider keys.

    Per key, B0 is the first successful balance before any paid row of that key,
    else the manually confirmed initial credits. Later balances only lower Rmin.
    A key without B0 contributes nothing; without any B0 nothing may be spent.
    """

    def __init__(
        self, *, spend_limit: int, credit_reserve: int, manual_initial_credits: int | None = None
    ) -> None:
        """Store the spending policy; manual initial credits apply to each key."""
        self.spend_limit = spend_limit
        self.credit_reserve = credit_reserve
        self.manual_initial_credits = manual_initial_credits

    def initial_balance(self, rows: list[LedgerRow]) -> int | None:
        """Return B0 of one key's rows."""
        for row in rows:
            if not row.is_balance:
                break
            if row.status == "SUCCESS" and row.remaining is not None:
                return row.remaining
        return self.manual_initial_credits

    def key_remaining(self, rows: list[LedgerRow]) -> int | None:
        """Return the remaining floor of one key, or None while its B0 is unknown."""
        b0 = self.initial_balance(rows)
        if b0 is None:
            return None
        paid = [row for row in rows if not row.is_balance]
        committed = sum(row.committed for row in paid)
        pending = sum(row.estimated for row in paid if row.unresolved)
        r_min = min([b0, *(row.remaining for row in rows if row.remaining is not None)])
        return max(0, min(b0 - committed, r_min - pending))

    def status(self, rows: Iterable[LedgerRow], key_ids: Iterable[str]) -> QuotaStatus:
        """Return the quota status over the configured ``key_ids``.

        Remaining credits count only configured keys; every paid row, including rows
        of keys no longer configured, counts against the spend limit.
        """
        rows = list(rows)
        by_key: dict[str, list[LedgerRow]] = {key_id: [] for key_id in key_ids}
        for row in rows:
            if row.key_id in by_key:
                by_key[row.key_id].append(row)
        remaining_by_key = {key: self.key_remaining(key_rows) for key, key_rows in by_key.items()}
        known = [value for value in remaining_by_key.values() if value is not None]
        paid = [row for row in rows if not row.is_balance]
        committed = sum(row.committed for row in paid)
        remaining = sum(known) if known else None
        available = 0
        if remaining is not None:
            available = max(0, min(self.spend_limit - committed, remaining - self.credit_reserve))
        return QuotaStatus(
            credits_charged=sum(row.charged or 0 for row in paid),
            credits_committed=committed,
            credits_remaining=remaining,
            spend_limit=self.spend_limit,
            credit_reserve=self.credit_reserve,
            available_to_spend=available,
            unresolved_calls=sum(1 for row in paid if row.unresolved),
            remaining_by_key=remaining_by_key,
        )
