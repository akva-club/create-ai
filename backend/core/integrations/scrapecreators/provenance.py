"""Stored and presented provenance of provider snapshots."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta

from pydantic import JsonValue

from backend.core.common.types import Identifier, JsonObject
from backend.core.integrations.scrapecreators.requests import ProviderRequest
from backend.core.videos.metrics import format_timestamp, parse_timestamp, require_aware

PROVIDER_NAME = "ScrapeCreators"


@dataclass(frozen=True)
class Provenance:
    """Where and when a snapshot was retrieved, and which fields are unknown."""

    endpoint: str
    source_url: str
    retrieved_at: datetime
    snapshot_id: str
    missing_fields: tuple[str, ...] = ()
    provider_observed_at: datetime | None = None
    provider: str = PROVIDER_NAME

    @classmethod
    def for_request(
        cls,
        request: ProviderRequest,
        *,
        retrieved_at: datetime,
        snapshot_id: Identifier,
        missing_fields: Iterable[str] = (),
        provider_observed_at: datetime | None = None,
    ) -> "Provenance":
        """Build provenance for a snapshot of this request."""
        return cls(
            endpoint=request.endpoint.path,
            source_url=request.source_url(),
            retrieved_at=retrieved_at,
            snapshot_id=str(snapshot_id),
            missing_fields=tuple(missing_fields),
            provider_observed_at=provider_observed_at,
        )

    def to_dict(self) -> JsonObject:
        """Return the stored form; presentation flags are computed on read."""
        observed = self.provider_observed_at
        return {
            "provider": self.provider,
            "endpoint": self.endpoint,
            "sourceUrl": self.source_url,
            "retrievedAt": format_timestamp(self.retrieved_at),
            "providerObservedAt": format_timestamp(observed) if observed else None,
            "snapshotId": self.snapshot_id,
            "isCached": False,
            "isStale": False,
            "missingFields": list(self.missing_fields),
        }

    @staticmethod
    def presented(
        stored: Mapping[str, JsonValue], *, now: datetime, stale_after: timedelta, is_cached: bool
    ) -> JsonObject:
        """Return a copy with isCached/isStale set; raise ValueError for a naive ``now``."""
        now = require_aware(now)
        retrieved = parse_timestamp(stored.get("retrievedAt"))
        stale = retrieved is None or now - retrieved > stale_after
        return {**stored, "isCached": is_cached, "isStale": stale}
