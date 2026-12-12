"""Project snapshots of provider data: cache lookup, persistence and presentation."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from django.db import transaction
from django.utils import timezone

from backend.core.common.types import JsonObject
from backend.core.creators.models import Creator, DataSnapshot
from backend.core.errors import DomainError
from backend.core.integrations.scrapecreators.parsing import VideoPage
from backend.core.integrations.scrapecreators.provenance import Provenance
from backend.core.integrations.scrapecreators.requests import ProviderRequest
from backend.core.projects.models import Project


@dataclass(frozen=True)
class CachePolicy:
    """How old a reusable snapshot may be (None: any age) and when it counts as stale."""

    max_age: timedelta | None
    stale_after: timedelta


@dataclass(frozen=True)
class ParsedPayload:
    """Normalized snapshot data, its unknown fields and the creator it describes."""

    data: JsonObject
    missing_fields: list[str] = field(default_factory=list)
    profile: JsonObject | None = None

    @classmethod
    def record(cls, data: JsonObject, *, is_profile: bool = False) -> "ParsedPayload":
        """Wrap one normalized record, keeping its ``missingFields``."""
        missing = data.get("missingFields")
        fields = [str(name) for name in missing] if isinstance(missing, list) else []
        return cls(data, fields, data if is_profile else None)

    @classmethod
    def video_page(cls, page: VideoPage) -> "ParsedPayload":
        """Wrap a video page with its bounded counters."""
        return cls(
            {
                "videos": list(page.videos),
                "returnedCount": page.returned_count,
                "duplicateCount": page.duplicate_count,
                "invalidCount": page.invalid_count,
            }
        )


@dataclass(frozen=True)
class FetchedSnapshot:
    """A persisted snapshot with presented provenance and the credits this fetch cost."""

    snapshot: DataSnapshot
    provenance: JsonObject
    cached: bool
    credits_charged: int


class InvalidCachedSnapshot(DomainError):
    """The cached response cannot be presented with reliable source information."""


class SnapshotStore:
    """Find reusable project snapshots and persist new ones with provenance."""

    def __init__(self, clock: Callable[[], datetime] = timezone.now) -> None:
        """Bind the clock used for retrieval times and cache age."""
        self._clock = clock

    def reusable(
        self, project: Project, request: ProviderRequest, policy: CachePolicy
    ) -> FetchedSnapshot | None:
        """Return the newest snapshot of this request allowed by ``policy``, if any."""
        snapshots = DataSnapshot.objects.filter(
            project=project, cache_key=request.cache_key(project.pk)
        )
        if policy.max_age is not None:
            snapshots = snapshots.filter(created_at__gte=self._clock() - policy.max_age)
        snapshot = snapshots.order_by("-created_at", "-id").first()
        if snapshot is None:
            return None
        if not isinstance(snapshot.provenance, dict):
            raise InvalidCachedSnapshot("INVALID_STORED_DATA", "Invalid saved source information.")
        try:
            return self._presented(snapshot, policy, cached=True, charged=0)
        except OverflowError as error:
            raise InvalidCachedSnapshot("INVALID_STORED_DATA", "Invalid source date.") from error

    def save(
        self,
        project: Project,
        request: ProviderRequest,
        kind: str,
        parsed: ParsedPayload,
        *,
        creator: Creator | None,
        policy: CachePolicy,
        charged: int,
    ) -> FetchedSnapshot:
        """Persist a snapshot, registering the creator a profile describes."""
        with transaction.atomic():
            owner = self._register(parsed.profile) if parsed.profile else creator
            snapshot_id = uuid.uuid4()
            provenance = Provenance.for_request(
                request,
                retrieved_at=self._clock(),
                snapshot_id=snapshot_id,
                missing_fields=parsed.missing_fields,
            )
            snapshot = DataSnapshot.objects.create(
                id=snapshot_id,
                project=project,
                creator=owner,
                kind=kind,
                endpoint=request.endpoint.path,
                cache_key=request.cache_key(project.pk),
                data=parsed.data,
                provenance=provenance.to_dict(),
            )
        return self._presented(snapshot, policy, cached=False, charged=charged)

    @staticmethod
    def _register(profile: JsonObject) -> Creator:
        """Create or update the creator identified by the provider ID."""
        creator, _ = Creator.objects.update_or_create(
            provider_id=str(profile["providerId"]),
            defaults={"handle": str(profile["handle"]), "profile_url": str(profile["profileUrl"])},
        )
        return creator

    def _presented(
        self, snapshot: DataSnapshot, policy: CachePolicy, *, cached: bool, charged: int
    ) -> FetchedSnapshot:
        """Attach read-time provenance flags to a snapshot."""
        provenance = Provenance.presented(
            snapshot.provenance,
            now=self._clock(),
            stale_after=policy.stale_after,
            is_cached=cached,
        )
        return FetchedSnapshot(snapshot, provenance, cached, charged)
