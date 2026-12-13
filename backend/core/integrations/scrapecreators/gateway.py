"""Provider data for a project: a reusable snapshot or one accounted call."""

from collections.abc import Callable
from datetime import timedelta
from uuid import UUID

from backend.core.common.types import JsonObject
from backend.core.creators.models import Creator, DataSnapshot
from backend.core.integrations.scrapecreators.calls import AccountedCaller
from backend.core.integrations.scrapecreators.parsing import ResponseParser
from backend.core.integrations.scrapecreators.requests import ProviderRequest
from backend.core.integrations.scrapecreators.snapshots import (
    CachePolicy,
    FetchedSnapshot,
    ParsedPayload,
    SnapshotStore,
)
from backend.core.projects.models import Project

AUDIENCE_STALE_AFTER = timedelta(hours=24)

type Parse = Callable[[JsonObject], ParsedPayload]


class ProviderGateway:
    """Serve provider data from the project cache or a single accounted call.

    Cache hits never touch the provider or the ledger. The latest audience estimate of
    any age is reused; a new one is bought only when none is saved or on ``refresh``.
    """

    def __init__(
        self,
        caller: AccountedCaller,
        parser: ResponseParser,
        store: SnapshotStore,
        *,
        cache_ttl: timedelta,
    ) -> None:
        """Bind collaborators and the cache lifetime."""
        self.caller = caller
        self.parser = parser
        self.store = store
        self.default_cache = CachePolicy(max_age=cache_ttl, stale_after=cache_ttl)
        self.audience_cache = CachePolicy(max_age=None, stale_after=AUDIENCE_STALE_AFTER)

    def users_search(
        self, project: Project, query: str, *, refresh: bool, operation_id: UUID
    ) -> FetchedSnapshot:
        """Return a creator search page."""
        return self._fetch(
            project,
            ProviderRequest.users_search(query),
            DataSnapshot.Kind.SEARCH,
            lambda payload: ParsedPayload({"creators": list(self.parser.users(payload))}),
            refresh=refresh,
            operation_id=operation_id,
        )

    def profile(
        self, project: Project, handle: str, *, refresh: bool, operation_id: UUID
    ) -> FetchedSnapshot:
        """Return a creator profile and record the creator."""
        return self._fetch(
            project,
            ProviderRequest.profile(handle),
            DataSnapshot.Kind.PROFILE,
            lambda payload: ParsedPayload.record(self.parser.profile(payload), is_profile=True),
            refresh=refresh,
            operation_id=operation_id,
        )

    def profile_videos(
        self, project: Project, creator: Creator, *, refresh: bool, operation_id: UUID
    ) -> FetchedSnapshot:
        """Return one page of the creator's newest videos."""
        return self._fetch(
            project,
            ProviderRequest.profile_videos(creator.handle),
            DataSnapshot.Kind.VIDEOS,
            lambda payload: ParsedPayload.video_page(
                self.parser.profile_videos(payload, creator.handle)
            ),
            refresh=refresh,
            operation_id=operation_id,
            creator=creator,
        )

    def references(
        self, project: Project, query: str, *, refresh: bool, operation_id: UUID, days: int = 7
    ) -> FetchedSnapshot:
        """Return a relevance-sorted page of recent videos for the query."""
        return self._fetch(
            project,
            ProviderRequest.references(query, days),
            DataSnapshot.Kind.REFERENCES,
            lambda payload: ParsedPayload.video_page(self.parser.keyword_videos(payload)),
            refresh=refresh,
            operation_id=operation_id,
        )

    def research_page(
        self, project: Project, query: str, days: int, *, refresh: bool, operation_id: UUID
    ) -> FetchedSnapshot:
        """Return one most-liked page of the last 7 or 30 days for the query."""
        return self._fetch(
            project,
            ProviderRequest.research(query, days),
            DataSnapshot.Kind.RESEARCH,
            lambda payload: ParsedPayload.video_page(self.parser.keyword_videos(payload)),
            refresh=refresh,
            operation_id=operation_id,
        )

    def trending_feed(
        self, project: Project, region: str, *, operation_id: UUID
    ) -> FetchedSnapshot:
        """Reuse the project's fresh country feed or account for one new page."""
        return self._fetch(
            project,
            ProviderRequest.trending_feed(region),
            DataSnapshot.Kind.TRENDING,
            lambda payload: ParsedPayload.video_page(self.parser.trending_feed(payload)),
            refresh=False,
            operation_id=operation_id,
        )

    def audience(
        self, project: Project, creator: Creator, *, refresh: bool, operation_id: UUID
    ) -> FetchedSnapshot:
        """Return the latest audience estimate, buying one (26 credits) when none is saved."""
        return self._fetch(
            project,
            ProviderRequest.audience(creator.handle),
            DataSnapshot.Kind.AUDIENCE,
            lambda payload: ParsedPayload.record(self.parser.audience(payload)),
            refresh=refresh,
            operation_id=operation_id,
            creator=creator,
            cache=self.audience_cache,
        )

    def _fetch(
        self,
        project: Project,
        request: ProviderRequest,
        kind: str,
        parse: Parse,
        *,
        refresh: bool,
        operation_id: UUID,
        creator: Creator | None = None,
        cache: CachePolicy | None = None,
    ) -> FetchedSnapshot:
        """Serve from cache unless ``refresh``; otherwise call, parse and persist.

        Raises DomainError (including ProviderCallError). Must not run inside a
        transaction, because the provider call happens between two short ones.
        A paid response that cannot be parsed stays charged and stores nothing.
        """
        policy = cache or self.default_cache
        if not refresh:
            cached = self.store.reusable(project, request, policy)
            if cached is not None:
                return cached
        response = self.caller.call(request, project=project, operation_id=operation_id)
        return self.store.save(
            project,
            request,
            kind,
            parse(response.payload),
            creator=creator,
            policy=policy,
            charged=response.credits_spent,
        )
