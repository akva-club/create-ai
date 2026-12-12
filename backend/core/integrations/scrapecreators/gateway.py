"""Cached, ledger-accounted provider fetches persisted as project snapshots."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from backend.core.common.types import JsonObject
from backend.core.creators.models import Creator, DataSnapshot
from backend.core.errors import DomainError
from backend.core.integrations.scrapecreators.client import (
    ProviderCallError,
    ProviderResponse,
    ScrapeCreatorsClient,
)
from backend.core.integrations.scrapecreators.ledger import CreditLedger
from backend.core.integrations.scrapecreators.parsing import ResponseParser, VideoPage
from backend.core.integrations.scrapecreators.provenance import Provenance
from backend.core.integrations.scrapecreators.quota import QuotaStatus
from backend.core.integrations.scrapecreators.requests import ProviderRequest
from backend.core.projects.models import Project

AUDIENCE_STALE_AFTER = timedelta(hours=24)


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


@dataclass(frozen=True)
class FetchedSnapshot:
    """A persisted snapshot with presented provenance and the credits this fetch cost."""

    snapshot: DataSnapshot
    provenance: JsonObject
    cached: bool
    credits_charged: int


def page_data(page: VideoPage, key: str) -> JsonObject:
    """Store a video page with its bounded counters."""
    return {
        key: list(page.videos),
        "returnedCount": page.returned_count,
        "duplicateCount": page.duplicate_count,
        "invalidCount": page.invalid_count,
    }


class ProviderGateway:
    """Serve provider data from the project cache or a single accounted call.

    Cache hits never touch the provider or the ledger. A miss reserves credits, sends
    the request outside any transaction, finalizes the ledger row and saves a snapshot.
    A key rejected with 401/402/403 is retired and the request is reserved again on
    the next key; every attempt has its own ledger row.
    """

    def __init__(
        self,
        client: ScrapeCreatorsClient,
        ledger: CreditLedger,
        parser: ResponseParser,
        *,
        cache_ttl: timedelta,
        clock: Callable[[], datetime] = timezone.now,
    ) -> None:
        """Bind collaborators and the cache lifetime."""
        self.client = client
        self.ledger = ledger
        self.parser = parser
        self.default_cache = CachePolicy(max_age=cache_ttl, stale_after=cache_ttl)
        self.audience_cache = CachePolicy(max_age=None, stale_after=AUDIENCE_STALE_AFTER)
        self._clock = clock

    def quota_status(self) -> QuotaStatus:
        """Return the current quota without contacting the provider."""
        return self.ledger.status()

    def refresh_balance(self) -> QuotaStatus:
        """Read the free credit balance of every active key and return the new quota."""
        request = ProviderRequest.credit_balance()
        for key in self.ledger.keys.active():
            call = self.ledger.reserve(request, project=None, operation_id=None, key=key)
            try:
                response = self.client.get(request, key)
            except ProviderCallError as error:
                self.ledger.fail(call, error)
                if error.http_status in self.client.ROTATE_STATUSES:
                    continue
                raise
            try:
                credits = self.parser.credit_balance(response.payload)
            except DomainError:
                self.ledger.succeed(call, response)
                raise
            self.ledger.succeed(call, response, remaining=credits)
            if credits == 0:
                self.ledger.keys.retire(key.key_id)
        return self.ledger.status()

    def users_search(
        self, project: Project, query: str, *, refresh: bool, operation_id: UUID
    ) -> FetchedSnapshot:
        """Return a creator search page."""
        return self._fetch(
            project,
            ProviderRequest.users_search(query),
            DataSnapshot.Kind.SEARCH,
            refresh=refresh,
            operation_id=operation_id,
            parse=lambda payload: ParsedPayload({"creators": list(self.parser.users(payload))}),
        )

    def profile(
        self, project: Project, handle: str, *, refresh: bool, operation_id: UUID
    ) -> FetchedSnapshot:
        """Return a creator profile and record the creator."""

        def parse(payload: JsonObject) -> ParsedPayload:
            """Normalize the profile and expose it for creator registration."""
            profile = self.parser.profile(payload)
            missing = profile.get("missingFields")
            fields = [str(name) for name in missing] if isinstance(missing, list) else []
            return ParsedPayload(profile, fields, profile)

        return self._fetch(
            project,
            ProviderRequest.profile(handle),
            DataSnapshot.Kind.PROFILE,
            refresh=refresh,
            operation_id=operation_id,
            parse=parse,
        )

    def profile_videos(
        self, project: Project, creator: Creator, *, refresh: bool, operation_id: UUID
    ) -> FetchedSnapshot:
        """Return one page of the creator's newest videos."""
        return self._fetch(
            project,
            ProviderRequest.profile_videos(creator.handle),
            DataSnapshot.Kind.VIDEOS,
            refresh=refresh,
            operation_id=operation_id,
            creator=creator,
            parse=lambda payload: ParsedPayload(
                page_data(self.parser.profile_videos(payload, creator.handle), "videos")
            ),
        )

    def references(
        self, project: Project, query: str, *, refresh: bool, operation_id: UUID
    ) -> FetchedSnapshot:
        """Return one relevance page of last week's videos for the query."""
        return self._fetch(
            project,
            ProviderRequest.references(query),
            DataSnapshot.Kind.REFERENCES,
            refresh=refresh,
            operation_id=operation_id,
            parse=lambda payload: ParsedPayload(
                page_data(self.parser.keyword_videos(payload), "references")
            ),
        )

    def research_page(
        self, project: Project, query: str, days: int, *, refresh: bool, operation_id: UUID
    ) -> FetchedSnapshot:
        """Return one most-liked page of the last 7 or 30 days for the query."""
        return self._fetch(
            project,
            ProviderRequest.research(query, days),
            DataSnapshot.Kind.RESEARCH,
            refresh=refresh,
            operation_id=operation_id,
            parse=lambda payload: ParsedPayload(
                page_data(self.parser.keyword_videos(payload), "videos")
            ),
        )

    def audience(
        self, project: Project, creator: Creator, *, refresh: bool, operation_id: UUID
    ) -> FetchedSnapshot:
        """Return the latest audience estimate; only ``refresh`` buys a new one (26 credits)."""

        def parse(payload: JsonObject) -> ParsedPayload:
            """Normalize the estimate and keep its unknown fields."""
            data = self.parser.audience(payload)
            missing = data.get("missingFields")
            fields = [str(name) for name in missing] if isinstance(missing, list) else []
            return ParsedPayload(data, fields)

        return self._fetch(
            project,
            ProviderRequest.audience(creator.handle),
            DataSnapshot.Kind.AUDIENCE,
            refresh=refresh,
            operation_id=operation_id,
            creator=creator,
            parse=parse,
            cache=self.audience_cache,
        )

    def _fetch(
        self,
        project: Project,
        request: ProviderRequest,
        kind: str,
        *,
        refresh: bool,
        operation_id: UUID,
        parse: Callable[[JsonObject], ParsedPayload],
        creator: Creator | None = None,
        cache: CachePolicy | None = None,
    ) -> FetchedSnapshot:
        """Serve from cache unless ``refresh``; otherwise call, parse and persist.

        Raises DomainError (including ProviderCallError). Must not run inside a
        transaction, because the provider call happens between two short ones.
        """
        policy = cache or self.default_cache
        if not refresh:
            reusable = self._cached(project, request, policy.max_age)
            if reusable is not None:
                return self._presented(reusable, policy.stale_after, cached=True, charged=0)
        response = self._call(project, request, operation_id)
        parsed = parse(response.payload)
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
        charged = response.credits_charged
        if charged is None:
            charged = request.endpoint.estimated_credits
        return self._presented(snapshot, policy.stale_after, cached=False, charged=charged)

    def _cached(
        self, project: Project, request: ProviderRequest, max_age: timedelta | None
    ) -> DataSnapshot | None:
        """Return the newest snapshot of this request, within ``max_age`` when given."""
        snapshots = DataSnapshot.objects.filter(
            project=project, cache_key=request.cache_key(project.pk)
        )
        if max_age is not None:
            snapshots = snapshots.filter(created_at__gte=self._clock() - max_age)
        return snapshots.order_by("-created_at", "-id").first()

    def _call(
        self, project: Project, request: ProviderRequest, operation_id: UUID
    ) -> ProviderResponse:
        """Reserve, send and finalize, moving to the next key after a key rejection."""
        while True:
            call = self.ledger.reserve(request, project=project, operation_id=operation_id)
            key = self.ledger.keys.key(call.key_id)
            try:
                response = self.client.get(request, key)
            except ProviderCallError as error:
                self.ledger.fail(call, error)
                if error.http_status in self.client.ROTATE_STATUSES:
                    continue
                raise
            self.ledger.succeed(call, response)
            return response

    @staticmethod
    def _register(profile: JsonObject) -> Creator:
        """Create or update the creator identified by the provider ID."""
        creator, _ = Creator.objects.update_or_create(
            provider_id=str(profile["providerId"]),
            defaults={"handle": str(profile["handle"]), "profile_url": str(profile["profileUrl"])},
        )
        return creator

    def _presented(
        self, snapshot: DataSnapshot, stale_after: timedelta, *, cached: bool, charged: int
    ) -> FetchedSnapshot:
        """Attach read-time provenance flags to a snapshot."""
        provenance = Provenance.presented(
            snapshot.provenance, now=self._clock(), stale_after=stale_after, is_cached=cached
        )
        return FetchedSnapshot(snapshot, provenance, cached, charged)
