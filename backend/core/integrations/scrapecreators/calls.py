"""Ledger-accounted provider calls with key retirement and rotation."""

from typing import Protocol
from uuid import UUID

from backend.core.integrations.models import ApiCall
from backend.core.integrations.scrapecreators.client import ProviderResponse
from backend.core.integrations.scrapecreators.errors import ProviderCallError
from backend.core.integrations.scrapecreators.keys import ApiKey, KeyPool
from backend.core.integrations.scrapecreators.ledger import CreditLedger
from backend.core.integrations.scrapecreators.requests import ProviderRequest
from backend.core.projects.models import Project


class ProviderTransport(Protocol):
    """Sends one vendor request with one key."""

    def send(self, request: ProviderRequest, key: ApiKey) -> ProviderResponse:
        """Return the response or raise ProviderCallError."""
        ...


class AccountedCaller:
    """Send requests with one ledger row per attempt; retire keys the vendor refuses.

    A key answering 401/402/403 or reporting zero credits leaves rotation. Paid
    requests then move to the next key; timeouts, 429 and 5xx never rotate.
    """

    def __init__(self, transport: ProviderTransport, ledger: CreditLedger, keys: KeyPool) -> None:
        """Bind the transport, the ledger and the shared key pool."""
        self.transport = transport
        self.ledger = ledger
        self.keys = keys

    def call(
        self, request: ProviderRequest, *, project: Project | None, operation_id: UUID
    ) -> ProviderResponse:
        """Pay with the first key able to and retry on the next key after a key refusal."""
        while True:
            call = self.ledger.reserve(request, project=project, operation_id=operation_id)
            try:
                return self._send(call, request, self.keys.key(call.key_id))
            except ProviderCallError as error:
                if not error.rejects_key:
                    raise

    def call_with_key(self, request: ProviderRequest, key: ApiKey) -> ProviderResponse:
        """Send a request outside any project with exactly ``key``; never rotate."""
        call = self.ledger.reserve(request, project=None, operation_id=None, key_id=key.key_id)
        return self._send(call, request, key)

    def _send(self, call: ApiCall, request: ProviderRequest, key: ApiKey) -> ProviderResponse:
        """Send once, finalize the reserved row and update the key's rotation state."""
        try:
            response = self.transport.send(request, key)
        except ProviderCallError as error:
            self.ledger.fail(call, error)
            if error.rejects_key:
                self.keys.retire(key.key_id, error.code)
            raise
        self.ledger.succeed(call, response)
        if response.exhausts_key:
            self.keys.retire(key.key_id)
        return response
