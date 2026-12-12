"""Creator discovery: provider search, parallel enrichment, scoring and saved runs."""

from collections.abc import Callable
from dataclasses import dataclass, field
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
from backend.core.creators.matches import (
    MatchAssembler,
    SavedSearch,
    SearchResult,
    SearchStatus,
    public_video,
)
from backend.core.creators.models import Creator, DataSnapshot, SearchRun
from backend.core.creators.progress import SearchProgress
from backend.core.creators.runs import Outcome, SearchRunRecorder
from backend.core.creators.services import result_creator
from backend.core.errors import DomainError
from backend.core.integrations.scrapecreators.quota import QuotaReader
from backend.core.integrations.scrapecreators.requests import OperationCosts, ProviderRequest
from backend.core.integrations.scrapecreators.snapshots import FetchedSnapshot
from backend.core.projects.models import Project
from backend.core.projects.services import owned

MAX_CANDIDATES = 5
ENRICHMENT_DEADLINE_SECONDS = 75.0


class CreatorSource(Protocol):
    """Provider data read by discovery, served from the project cache when fresh."""

    def users_search(
        self, project: Project, query: str, *, refresh: bool, operation_id: UUID
    ) -> FetchedSnapshot:
        """Return a creator search page."""
        ...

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
        self, project: Project, query: str, *, refresh: bool, operation_id: UUID
    ) -> FetchedSnapshot:
        """Return one page of last week's videos for the query."""
        ...

    def audience(
        self, project: Project, creator: Creator, *, refresh: bool, operation_id: UUID
    ) -> FetchedSnapshot:
        """Return the latest audience estimate, buying one when needed."""
        ...


@dataclass(frozen=True)
class Enrichment:
    """Profile and video page of one candidate, and the errors of steps that failed."""

    handle: str
    profile: FetchedSnapshot | None = None
    videos: FetchedSnapshot | None = None
    errors: list[DomainError] = field(default_factory=list)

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

    def search(self, user: Actor, project_id: Identifier, query: object) -> SearchRun:
        """Search creators for the latest brief; spends at most 12 credits."""
        project = owned(user, project_id)
        query = ProviderRequest.clean_query(query, ProviderRequest.SEARCH_QUERY_MAX)
        brief = project.briefs.order_by("-version").first()
        if brief is None:
            invalid("Confirm a brief before searching for creators.")
        with operation(project) as operation_id:
            self.quota.status().require(OperationCosts.SEARCH)
            run = self.runs.start(project, brief, query, operation_id)
            progress = SearchProgress(run.pk)
            progress.start()
            return self.runs.complete(
                run, lambda: self._search(project, brief, query, operation_id, progress)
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
        query: str,
        operation_id: UUID,
        progress: SearchProgress,
    ) -> Outcome:
        """Fetch candidates, enrich them in parallel, then fetch references."""
        started = self._timer()
        search = self.source.users_search(project, query, refresh=False, operation_id=operation_id)
        handles = [str(row["handle"]) for row in search.snapshot.data["creators"]]
        handles = handles[:MAX_CANDIDATES]
        result = SearchResult(search, len(handles))
        progress.found(len(handles))
        enrichments = self.runner.map(
            lambda handle: self._tracked_enrich(project, handle, operation_id, started, progress),
            handles,
        )
        now = self._clock()
        for enrichment in enrichments:
            for error in enrichment.errors:
                result.fail(error, handle=enrichment.handle)
            for snapshot in enrichment.fetched:
                result.record(snapshot)
            if enrichment.profile is not None:
                creator = self._profile_creator(enrichment.profile)
                result.matches.append(
                    self.assembler.match(
                        creator,
                        enrichment.profile,
                        enrichment.videos,
                        search_snapshot_id=result.search_snapshot_id,
                        keywords=brief.data["keywords"],
                        audience_verified=self._audience_verified(project, creator),
                        now=now,
                    )
                )
        if self._expired(started):
            result.fail(self._deadline(), query=query)
            return result.status, result.payload()
        progress.references()
        try:
            references = self.source.references(
                project, query, refresh=False, operation_id=operation_id
            )
        except DomainError as error:
            result.fail(error, query=query)
        else:
            result.record(references)
            result.references = [
                public_video(video, references.provenance)
                for video in references.snapshot.data["videos"]
            ]
        return result.status, result.payload()

    def _tracked_enrich(
        self,
        project: Project,
        handle: str,
        operation_id: UUID,
        started: float,
        progress: SearchProgress,
    ) -> Enrichment:
        """Enrich one candidate and count it as read whatever the outcome."""
        try:
            return self._enrich(project, handle, operation_id, started, progress)
        finally:
            progress.candidate_read()

    def _enrich(
        self,
        project: Project,
        handle: str,
        operation_id: UUID,
        started: float,
        progress: SearchProgress,
    ) -> Enrichment:
        """Fetch one candidate's profile and video page; runs on a worker thread."""
        if self._expired(started):
            return Enrichment(handle, errors=[self._deadline()])
        try:
            profile = self.source.profile(project, handle, refresh=False, operation_id=operation_id)
        except DomainError as error:
            return Enrichment(handle, errors=[error])
        finally:
            progress.profile_read()
        if self._expired(started):
            return Enrichment(handle, profile, errors=[self._deadline()])
        try:
            videos = self.source.profile_videos(
                project, self._profile_creator(profile), refresh=False, operation_id=operation_id
            )
        except DomainError as error:
            return Enrichment(handle, profile, errors=[error])
        return Enrichment(handle, profile, videos)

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
        refreshed = self.assembler.match(
            creator,
            profile,
            videos,
            search_snapshot_id=saved.search_snapshot_id,
            keywords=source.brief.data["keywords"],
            audience_verified=self._audience_verified(project, creator),
            now=self._clock(),
        )
        return SearchStatus.MIXED, saved.replacing(refreshed)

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
