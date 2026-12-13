"""Creator discovery: provider search, parallel enrichment, scoring and saved runs."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from time import monotonic
from typing import Protocol
from uuid import UUID

from django.utils import timezone

from backend.core.briefs.models import BriefRevision
from backend.core.common.concurrency import TaskRunner
from backend.core.common.operations import operation
from backend.core.common.types import Actor, Identifier
from backend.core.common.validation import identifier, invalid
from backend.core.creators.directions import search_queries
from backend.core.creators.matches import (
    MatchAssembler,
    SavedSearch,
    SearchResult,
    SearchStatus,
)
from backend.core.creators.models import Creator, DataSnapshot, SearchRun
from backend.core.creators.progress import SearchProgress
from backend.core.creators.runs import Outcome, SearchRunRecorder
from backend.core.creators.selection import Candidate, SearchFilters, rank_authors, seen_creators
from backend.core.creators.services import result_creator
from backend.core.errors import DomainError
from backend.core.integrations.scrapecreators.quota import QuotaReader
from backend.core.integrations.scrapecreators.requests import OperationCosts
from backend.core.integrations.scrapecreators.snapshots import FetchedSnapshot
from backend.core.projects.models import Project
from backend.core.projects.services import owned
from backend.core.research.sampling import PageMerger, QueryPage

DISCOVERY_WORKERS = 5
ENRICHMENT_DEADLINE_SECONDS = 75.0


class CreatorSource(Protocol):
    """Provider data read by discovery, served from the project cache when fresh."""

    def profile(
        self, project: Project, handle: str, *, refresh: bool, operation_id: UUID
    ) -> FetchedSnapshot:
        """Return a profile snapshot linked to its registered creator."""
        ...

    def profile_videos(
        self, project: Project, creator: Creator, *, refresh: bool, operation_id: UUID
    ) -> FetchedSnapshot:
        """Return one page of the creator's newest videos."""
        ...

    def references(
        self, project: Project, query: str, *, refresh: bool, operation_id: UUID, days: int
    ) -> FetchedSnapshot:
        """Return one page of recent videos for the query."""
        ...

    def audience(
        self, project: Project, creator: Creator, *, refresh: bool, operation_id: UUID
    ) -> FetchedSnapshot:
        """Return the latest audience estimate, buying one when needed."""
        ...


@dataclass(frozen=True)
class Enrichment:
    """Profile and video page of one candidate, and the errors of steps that failed."""

    candidate: Candidate
    profile: FetchedSnapshot | None = None
    videos: FetchedSnapshot | None = None
    error: DomainError | None = None
    rejection: str | None = None

    @property
    def fetched(self) -> list[FetchedSnapshot]:
        """Return the snapshots this enrichment produced."""
        return [snapshot for snapshot in (self.profile, self.videos) if snapshot is not None]


class CreatorDiscovery:
    """Search, enrich and score creators for a project and save each run.

    Every entrypoint holds the project's operation lock. Candidates are enriched in
    parallel; provider calls happen outside database transactions.
    """

    def __init__(
        self,
        source: CreatorSource,
        quota: QuotaReader,
        runs: SearchRunRecorder,
        assembler: MatchAssembler,
        runner: TaskRunner,
        *,
        clock: Callable[[], datetime] = timezone.now,
        timer: Callable[[], float] = monotonic,
    ) -> None:
        """Bind the provider source, quota, run recorder, match assembler and runner."""
        self.source = source
        self.quota = quota
        self.runs = runs
        self.assembler = assembler
        self.runner = runner
        self._clock = clock
        self._timer = timer

    def search(
        self,
        user: Actor,
        project_id: Identifier,
        query: object,
        filters: SearchFilters | None = None,
    ) -> SearchRun:
        """Search recent videos within the confirmed spend ceiling and activity rules."""
        project = owned(user, project_id)
        queries = search_queries(query)
        filters = filters or SearchFilters()
        brief = project.briefs.order_by("-version").first()
        if brief is None:
            invalid("Confirm a brief before searching for creators.")
        with operation(project) as operation_id:
            self.quota.status().require(filters.limit)
            run = self.runs.start(project, brief, ", ".join(queries), operation_id)
            progress = SearchProgress(run.pk)
            progress.start()
            return self.runs.complete(
                run, lambda: self._search(project, brief, queries, filters, operation_id, progress)
            )

    def verify_audience(
        self, user: Actor, project_id: Identifier, creator_id: Identifier, refresh: bool
    ) -> DataSnapshot:
        """Return a saved audience estimate of a result creator, or buy one (26 credits)."""
        project = owned(user, project_id)
        creator = result_creator(project, creator_id)
        with operation(project) as operation_id:
            fetched = self.source.audience(
                project, creator, refresh=refresh, operation_id=operation_id
            )
        return fetched.snapshot

    def refresh_metrics(
        self,
        user: Actor,
        project_id: Identifier,
        search_run_id: Identifier,
        creator_id: Identifier,
    ) -> SearchRun:
        """Save a MIXED copy of a search with one creator's profile and videos refetched."""
        project = owned(user, project_id)
        source = (
            SearchRun.objects.select_related("brief")
            .filter(pk=identifier(search_run_id), project=project)
            .first()
        )
        if source is None or source.status in (SearchStatus.RUNNING, SearchStatus.FAILED):
            invalid("A completed search from this project is required.")
        saved = SavedSearch(source.result)
        creator_key = str(identifier(creator_id))
        if creator_key not in saved.creator_ids:
            invalid("The creator is absent from this search.")
        creator = Creator.objects.get(pk=creator_key)
        with operation(project) as operation_id:
            self.quota.status().require(OperationCosts.REFRESH_CREATOR)
            run = self.runs.start(project, source.brief, source.query, operation_id)
            return self.runs.complete(
                run, lambda: self._refreshed(project, source, saved, creator, operation_id)
            )

    def _search(
        self,
        project: Project,
        brief: BriefRevision,
        queries: list[str],
        filters: SearchFilters,
        operation_id: UUID,
        progress: SearchProgress,
    ) -> Outcome:
        """Search the week, widen sparse topics, then verify the strongest unique authors."""
        started = self._timer()
        target = (filters.limit - len(queries)) // OperationCosts.REFRESH_CREATOR
        result, candidates, remaining = self._find_authors(
            project, queries, filters, operation_id, started, target
        )
        checked = 0
        while checked < min(len(candidates), target * 2) and len(result.matches) < target:
            capacity = min(
                remaining // OperationCosts.REFRESH_CREATOR,
                target - len(result.matches),
                target * 2 - checked,
            )
            if capacity <= 0:
                break
            if self._expired(started):
                result.fail(self._deadline())
                break
            batch = candidates[checked : checked + capacity]
            checked += len(batch)
            progress.found(checked)
            enrichments = self.runner.map(
                lambda author: self._enrich(
                    project, author, filters, operation_id, started, progress
                ),
                batch,
            )
            for enrichment in enrichments:
                for snapshot in enrichment.fetched:
                    remaining -= snapshot.credits_charged
                    result.record(snapshot)
                if enrichment.error is not None:
                    # Reserve a possibly charged failed step, even when its outcome is unknown.
                    remaining -= 1
                self._evaluate(project, brief, enrichment, result)
        return result.status, result.payload()

    def _find_authors(
        self,
        project: Project,
        queries: list[str],
        filters: SearchFilters,
        operation_id: UUID,
        started: float,
        target: int,
    ) -> tuple[SearchResult, list[Candidate], int]:
        """Merge dated videos across topics and retain enough credit to check the pool."""
        seen = seen_creators(project) if filters.exclude_seen else set()
        pages: list[QueryPage] = []
        snapshots: list[FetchedSnapshot] = []
        remaining = filters.limit
        merger = PageMerger()
        topics = queries
        for days in (7, 30):
            responses = self.runner.map(
                lambda q, window=days: self._page(project, q, window, started, operation_id),
                topics,
            )
            for query, response in zip(topics, responses, strict=True):
                if isinstance(response, DomainError):
                    remaining -= 1
                    pages.append(QueryPage.failed(query, response))
                else:
                    remaining -= response.credits_charged
                    snapshots.append(response)
                    pages.append(QueryPage.fetched(query, response))
            if not snapshots:
                raise next(error for error in responses if isinstance(error, DomainError))
            sample = merger.merge(pages, self._clock(), min(days, filters.active_days))
            authors = rank_authors(sample.eligible)
            candidates = [c for c in authors if c.provider_id not in seen]
            # Widen only if another author could still be checked after buying extra pages.
            spare = remaining - (len(candidates) + 1) * OperationCosts.REFRESH_CREATOR
            topics = [p.query for p in pages if p.ok][: max(0, spare)]
            if (
                days == 30
                or filters.active_days <= 7
                or len(candidates) >= target
                or not topics
                or self._expired(started)
            ):
                break
        result = SearchResult(
            snapshots, filters, authors, sample.eligible, len(authors) - len(candidates)
        )
        result.partial_errors.extend(sample.partial_errors)
        return result, candidates, remaining

    def _page(
        self, project: Project, query: str, days: int, started: float, operation_id: UUID
    ) -> FetchedSnapshot | DomainError:
        """Collect a topic independently so a partial response retains successful pages."""
        if self._expired(started):
            return self._deadline()
        try:
            return self.source.references(
                project, query, days=days, refresh=False, operation_id=operation_id
            )
        except DomainError as error:
            return error

    def _evaluate(
        self, project: Project, brief: BriefRevision, item: Enrichment, result: SearchResult
    ) -> None:
        """Associate the author with the exact source video and apply the saved thresholds."""
        candidate = item.candidate
        if item.error is not None:
            result.fail(item.error, handle=candidate.handle)
            result.exclude(candidate, [item.error.message])
            return
        if item.rejection is not None:
            result.exclude(candidate, [item.rejection])
            return
        if item.profile is None or item.videos is None:
            raise DomainError("INVALID_STORED_DATA", "Creator verification is incomplete.")
        creator = self._profile_creator(item.profile)
        now = self._clock()
        match = self.assembler.match(
            creator,
            item.profile,
            item.videos,
            search_snapshot_id=candidate.video["provenance"]["snapshotId"],
            source_video_id=candidate.video["providerVideoId"],
            topics=candidate.topics,
            keywords=brief.data["keywords"],
            audience_verified=self._audience_verified(project, creator),
            now=now,
        )
        result.add(candidate, match, now)

    def _enrich(
        self,
        project: Project,
        candidate: Candidate,
        filters: SearchFilters,
        operation_id: UUID,
        started: float,
        progress: SearchProgress,
    ) -> Enrichment:
        """Skip the video call for mismatched identity or insufficient followers."""
        profile = None
        try:
            try:
                if self._expired(started):
                    return Enrichment(candidate, error=self._deadline())
                profile = self.source.profile(
                    project, candidate.handle, refresh=False, operation_id=operation_id
                )
            finally:
                progress.profile_read()
            creator = self._profile_creator(profile)
            if creator.provider_id != candidate.provider_id:
                return Enrichment(
                    candidate, profile, rejection="Profile no longer matches the video author"
                )
            reason = filters.profile_reason(profile.snapshot.data)
            if reason:
                return Enrichment(candidate, profile, rejection=reason)
            if self._expired(started):
                return Enrichment(candidate, profile, error=self._deadline())
            videos = self.source.profile_videos(
                project, creator, refresh=False, operation_id=operation_id
            )
            return Enrichment(candidate, profile, videos)
        except DomainError as error:
            return Enrichment(candidate, profile, error=error)
        finally:
            progress.candidate_read()

    def _refreshed(
        self,
        project: Project,
        source: SearchRun,
        saved: SavedSearch,
        creator: Creator,
        operation_id: UUID,
    ) -> Outcome:
        """Refetch one creator and reuse every other saved source of ``source``."""
        profile = self.source.profile(
            project, creator.handle, refresh=True, operation_id=operation_id
        )
        if self._profile_creator(profile).pk != creator.pk:
            invalid("The handle now belongs to another creator; run a new search.")
        videos = self.source.profile_videos(
            project, creator, refresh=True, operation_id=operation_id
        )
        original = saved.original(str(creator.pk))
        now = self._clock()
        refreshed = self.assembler.match(
            creator,
            profile,
            videos,
            search_snapshot_id=original["evidenceIds"][0],
            source_video_id=original.get("sourceVideoId"),
            topics=original.get("matchedDirections", []),
            keywords=source.brief.data["keywords"],
            audience_verified=self._audience_verified(project, creator),
            now=now,
        )
        return SearchStatus.MIXED, saved.replacing(refreshed, now)

    def _expired(self, started: float) -> bool:
        """Return True once the enrichment time budget has run out."""
        return self._timer() - started > ENRICHMENT_DEADLINE_SECONDS

    @staticmethod
    def _profile_creator(profile: FetchedSnapshot) -> Creator:
        """Return the creator a profile snapshot was registered for."""
        creator = profile.snapshot.creator
        if creator is None:
            raise DomainError("INVALID_STORED_DATA", "A profile snapshot has no creator.")
        return creator

    @staticmethod
    def _audience_verified(project: Project, creator: Creator) -> bool:
        """Return True when the project holds an audience estimate of the creator."""
        return DataSnapshot.objects.filter(
            project=project, creator=creator, kind=DataSnapshot.Kind.AUDIENCE
        ).exists()

    @staticmethod
    def _deadline() -> DomainError:
        """Return the error recorded for steps skipped after the time budget ran out."""
        return DomainError("DEADLINE_EXCEEDED", "The search time budget ran out before this step.")
