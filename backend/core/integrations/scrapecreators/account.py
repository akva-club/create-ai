"""Provider credit balances per key and the spendable quota."""

from dataclasses import dataclass

from backend.core.errors import DomainError
from backend.core.integrations.scrapecreators.calls import AccountedCaller
from backend.core.integrations.scrapecreators.errors import SCHEMA_CHANGED, ProviderCallError
from backend.core.integrations.scrapecreators.keys import KeyPool
from backend.core.integrations.scrapecreators.ledger import CreditLedger
from backend.core.integrations.scrapecreators.quota import QuotaStatus
from backend.core.integrations.scrapecreators.requests import ProviderRequest


@dataclass(frozen=True)
class KeyBalance:
    """Known remaining credits of one key and why it left rotation, if it did."""

    key_id: str
    remaining: int | None
    retired_reason: str | None


class CreditAccount:
    """Free balance checks and the spending state of the configured keys."""

    def __init__(self, caller: AccountedCaller, ledger: CreditLedger, keys: KeyPool) -> None:
        """Bind the accounted caller, the ledger and the shared key pool."""
        self.caller = caller
        self.ledger = ledger
        self.keys = keys

    def refresh(self) -> QuotaStatus:
        """Read the free balance of every active key; skip keys the vendor refuses."""
        request = ProviderRequest.credit_balance()
        for key in self.keys.active():
            try:
                response = self.caller.call_with_key(request, key)
            except ProviderCallError as error:
                if error.rejects_key:
                    continue
                raise
            if response.credits_remaining is None:
                raise DomainError(SCHEMA_CHANGED, "Credit balance response has no creditCount.")
        return self.ledger.status()

    def balances(self, status: QuotaStatus) -> list[KeyBalance]:
        """Return each configured key's remaining credits in rotation order."""
        retired = self.keys.retired()
        return [
            KeyBalance(key_id, status.remaining_by_key.get(key_id), retired.get(key_id))
            for key_id in self.keys.key_ids
        ]
