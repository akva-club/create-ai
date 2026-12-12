"""Creator discovery: provider search, enrichment, scoring and saved search runs."""

from collections.abc import Callable
from copy import deepcopy
from datetime import datetime
from time import monotonic
from typing import Protocol
from uuid import UUID

from django.utils import timezone

from backend.core.briefs.models import BriefRevision
from backend.core.common.operations import operation
from backend.core.common.types import Actor, Identifier, JsonObject
from backend.core.common.validation import identifier, invalid
from backend.core.creators.matches import MatchAssembler, SearchResult, SearchStatus, public_video
from backend.core.creators.models import Creator, DataSnapshot, SearchRun
from backend.core.creators.services import result_creator
from backend.core.errors import DomainError
from backend.core.integrations.scrapecreators.errors import QUOTA_EXCEEDED
from backend.core.integrations.scrapecreators.quota import QuotaStatus
from backend.core.integrations.scrapecreators.requests import OperationCosts, ProviderRequest
from backend.core.integrations.scrapecreators.snapshots import FetchedSnapshot
from backend.core.projects.models import Project
from backend.core.projects.services import owned

MAX_CANDIDATES = 5
ENRICHMENT_DEADLINE_SECONDS = 75.0

type Outcome = tuple[str, JsonObject]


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


class CreditMeter(Protocol):
    """Spendable provider credits and the charges of one operation."""

    def status(self) -> QuotaStatus:
        """Return the current quota."""
        ...

    def charged(self, operation_id: UUID) -> int:
        """Return the credits charged for ``operation_id``."""
        ...


class CreatorDiscovery:
    """Search, enrich and score creators for a project and save each run.

    Every entrypoint holds the project's operation lock; provider calls happen
    outside database transactions. A failed run is saved as FAILED and its domain
    error is raised.
    """

    def __init__(
        self,
        source: CreatorSource,
        meter: CreditMeter,
        assembler: MatchAssembler,
        *,
        clock: Callable[[], datetime] = timezone.now,
        timer: Callable[[], float] = monotonic,
    ) -> None:
        """Bind the provider source, the credit meter, the match assembler and clocks."""
        self.source = source
        self.meter = meter
        self.assembler = assembler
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
            self._require_credits(OperationCosts.SEARCH)
            run = SearchRun.objects.create(
                id=operation_id, project=project, brief=brief, query=query
            )
            return self._complete(run, lambda: self._search(project, brief, query, operation_id))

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
        creator_key = str(identifier(creator_id))
        if creator_key not in {match.get("creatorId") for match in source.result["matches"]}:
            invalid("The creator is absent from this search.")
        creator = Creator.objects.get(pk=creator_key)
        with operation(project) as operation_id:
            self._require_credits(OperationCosts.REFRESH_CREATOR)
            run = SearchRun.objects.create(
                id=operation_id, project=project, brief=source.brief, query=source.query
            )
            return self._complete(
                run, lambda: self._refreshed(project, source, creator, operation_id)
            )

    def _search(
        self, project: Project, brief: BriefRevision, query: str, operation_id: UUID
    ) -> Outcome:
        """Fetch candidates, their profiles and videos, then references."""
        started = self._timer()
        search = self.source.users_search(project, query, refresh=False, operation_id=operation_id)
        candidates = search.snapshot.data["creators"][:MAX_CANDIDATES]
        result = SearchResult(search, len(candidates))
        now = self._clock()
        for candidate in candidates:
            handle = str(candidate["handle"])
            if self._timer() - started > ENRICHMENT_DEADLINE_SECONDS:
                result.fail(self._deadline(), handle=handle)
                continue
            try:
                profile = result.fetched(
                    self.source.profile(project, handle, refresh=False, operation_id=operation_id)
                )
            except DomainError as error:
                result.fail(error, handle=handle)
                continue
            creator = self._profile_creator(profile)
            try:
                videos = result.fetched(
                    self.source.profile_videos(
                        project, creator, refresh=False, operation_id=operation_id
                    )
                )
            except DomainError as error:
                result.fail(error, handle=handle)
                videos = None
            result.matches.append(
                self.assembler.match(
                    creator,
                    profile,
                    videos,
                    search_snapshot_id=result.search_snapshot_id,
                    keywords=brief.data["keywords"],
                    audience_verified=self._audience_verified(project, creator),
                    now=now,
                )
            )
        if self._timer() - started > ENRICHMENT_DEADLINE_SECONDS:
            result.fail(self._deadline(), query=query)
        else:
            try:
                references = result.fetched(
                    self.source.references(project, query, refresh=False, operation_id=operation_id)
                )
                result.references = [
                    public_video(video, references.provenance)
                    for video in references.snapshot.data["videos"]
                ]
            except DomainError as error:
                result.fail(error, query=query)
        return result.status, result.payload()

    def _refreshed(
        self, project: Project, source: SearchRun, creator: Creator, operation_id: UUID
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
            search_snapshot_id=str(source.result["provenance"]["snapshotId"]),
            keywords=source.brief.data["keywords"],
            audience_verified=self._audience_verified(project, creator),
            now=self._clock(),
        )
        result = {
            key: deepcopy(source.result[key])
            for key in ("matches", "references", "partialErrors", "provenance")
        }
        result["matches"] = [
            refreshed if match["creatorId"] == str(creator.pk) else match
            for match in result["matches"]
        ]
        return SearchStatus.MIXED, result

    def _complete(self, run: SearchRun, build: Callable[[], Outcome]) -> SearchRun:
        """Save the outcome of ``build``; save FAILED and re-raise when it fails."""
        try:
            status, result = build()
            self._finish(run, status, result)
        except DomainError as error:
            failure = {"code": error.code, "message": error.message, "query": run.query}
            self._finish(run, SearchStatus.FAILED, {"partialErrors": [failure]})
            raise
        finally:
            SearchRun.objects.filter(pk=run.pk, status=SearchStatus.RUNNING).update(
                status=SearchStatus.FAILED, finished_at=self._clock()
            )
        run.refresh_from_db()
        return run

    def _finish(self, run: SearchRun, status: str, result: JsonObject) -> None:
        """Write the final status, result and charged credits of a running run."""
        SearchRun.objects.filter(pk=run.pk, status=SearchStatus.RUNNING).update(
            status=status,
            result=result,
            credits=self.meter.charged(run.pk),
            finished_at=self._clock(),
        )

    def _require_credits(self, cost: int) -> None:
        """Raise QUOTA_EXCEEDED unless the operation's upper credit bound is spendable."""
        if not self.meter.status().can_spend(cost):
            raise DomainError(
                QUOTA_EXCEEDED, f"This operation may need up to {cost} provider credits."
            )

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
