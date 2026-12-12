"""Idea research: plan, fetch query pages, generate validated ideas, and regroup."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from time import monotonic
from typing import Protocol
from uuid import UUID

from django.utils import timezone

from backend.core.briefs.models import BriefRevision
from backend.core.common.concurrency import TaskRunner
from backend.core.common.operations import operation
from backend.core.common.types import Actor, Identifier, JsonObject
from backend.core.common.validation import identifier, invalid
from backend.core.errors import DomainError
from backend.core.integrations.ollama import CopyGenerator
from backend.core.integrations.scrapecreators.quota import QuotaReader
from backend.core.integrations.scrapecreators.requests import OperationCosts
from backend.core.integrations.scrapecreators.snapshots import FetchedSnapshot
from backend.core.projects.models import Project
from backend.core.projects.services import owned
from backend.core.research.contracts import ResearchCopy
from backend.core.research.models import IdeaResearchRun
from backend.core.research.planning import QueryPlanner, ResearchRequest
from backend.core.research.report import ResearchReport
from backend.core.research.runs import (
    GenerationMode,
    ResearchOutcome,
    ResearchRunRecorder,
    RunStatus,
)
from backend.core.research.sampling import PageMerger, QueryPage, ResearchSample
from backend.core.research.validation import IdeaValidator

RUN_DEADLINE_SECONDS = 90.0
FETCH_CUTOFF_SECONDS = 55.0
GENERATION_TIMEOUT_SECONDS = 45.0


class ResearchSource(Protocol):
    """Keyword video pages read by research, served from the project cache when fresh."""

    def research_page(
        self, project: Project, query: str, days: int, *, refresh: bool, operation_id: UUID
    ) -> FetchedSnapshot:
        """Return one most-liked page of the last ``days`` days for the query."""
        ...


@dataclass(frozen=True)
class IdeaGeneration:
    """Validated ideas of one model call, or why there are none."""

    mode: str
    ideas: list[JsonObject] = field(default_factory=list)
    model: str = ""
    error: str = ""

    @property
    def validated(self) -> bool:
        """Return True when the ideas passed model output validation."""
        return self.mode == GenerationMode.OLLAMA


class IdeaResearch:
    """Plan, run and regroup idea research for a project.

    ``run`` and ``regroup`` hold the project's operation lock. Query pages are
    fetched in parallel outside database transactions; ``plan`` and ``regroup``
    make no provider calls.
    """

    def __init__(
        self,
        source: ResearchSource,
        quota: QuotaReader,
        runs: ResearchRunRecorder,
        generator: CopyGenerator,
        runner: TaskRunner,
        *,
        clock: Callable[[], datetime] = timezone.now,
        timer: Callable[[], float] = monotonic,
    ) -> None:
        """Bind the provider source, quota, run recorder, generator and runner."""
        self.source = source
        self.quota = quota
        self.runs = runs
        self.generator = generator
        self.runner = runner
        self.planner = QueryPlanner()
        self.merger = PageMerger()
        self._clock = clock
        self._timer = timer

    def plan(
        self, user: Actor, project_id: Identifier, queries: object, days: object
    ) -> JsonObject:
        """Return the cost estimate; with no queries, suggest them from the brief."""
        project = owned(user, project_id)
        brief = self._latest_brief(project)
        if queries == []:
            data = brief.data
            queries = self.planner.suggest("", data["keywords"], data["genre"])
            if not queries:
                invalid("Add brief keywords or enter a query.")
        request = ResearchRequest.validated(queries, days)
        return self.planner.plan(request.queries, self.quota.status().available_to_spend)

    def run(
        self, user: Actor, project_id: Identifier, queries: object, days: object
    ) -> IdeaResearchRun:
        """Research ideas for the latest brief; spends at most one credit per query."""
        project = owned(user, project_id)
        request = ResearchRequest.validated(queries, days)
        brief = self._latest_brief(project)
        with operation(project) as operation_id:
            self.quota.status().require(len(request.queries) * OperationCosts.RESEARCH_PER_QUERY)
            run = self.runs.start(project, brief, request.queries, request.days, operation_id)
            return self.runs.complete(
                run, lambda: self._research(project, brief, request, operation_id)
            )

    def regroup(
        self, user: Actor, project_id: Identifier, research_run_id: Identifier
    ) -> IdeaResearchRun:
        """Generate new ideas from a saved run's sample; makes no provider calls."""
        project = owned(user, project_id)
        parent = (
            IdeaResearchRun.objects.select_related("brief")
            .filter(pk=identifier(research_run_id), project=project)
            .first()
        )
        finished = parent is not None and parent.status not in (RunStatus.RUNNING, RunStatus.FAILED)
        if parent is None or not finished or not parent.result.get("videos"):
            invalid("A completed research run with saved videos is required.")
        with operation(project) as operation_id:
            run = self.runs.start(
                project, parent.brief, parent.queries, parent.days, operation_id, parent=parent
            )
            return self.runs.complete(run, lambda: self._regrouped(project, parent))

    def _research(
        self, project: Project, brief: BriefRevision, request: ResearchRequest, operation_id: UUID
    ) -> ResearchOutcome:
        """Fetch pages, build the sample and generate ideas within the run deadline."""
        started = self._timer()
        pages = self.runner.map(
            lambda query: self._page(project, query, request.days, operation_id, started),
            request.queries,
        )
        if not any(page.ok for page in pages):
            raise DomainError(pages[0].status, pages[0].message)
        now = self._clock()
        merged = self.merger.merge(pages, now, request.days)
        sample = ResearchSample.build(merged.eligible, brief.data["keywords"], now, request.days)
        remaining = RUN_DEADLINE_SECONDS - (self._timer() - started)
        generation = self._generate(
            project, brief, request.queries, sample, min(GENERATION_TIMEOUT_SECONDS, remaining)
        )
        data = ResearchReport.data(
            merged=merged,
            sample=sample,
            ideas=generation.ideas,
            pages=pages,
            days=request.days,
            llm_output_validated=generation.validated,
        )
        status = ResearchReport.status(pages, len(sample.videos))
        return ResearchOutcome(
            status, data, generation.mode, model=generation.model, error=generation.error
        )

    def _regrouped(self, project: Project, parent: IdeaResearchRun) -> ResearchOutcome:
        """Generate ideas again from the parent's saved sample."""
        sample = ResearchSample(list(parent.result["videos"]))
        generation = self._generate(
            project, parent.brief, parent.queries, sample, GENERATION_TIMEOUT_SECONDS
        )
        data = ResearchReport.regrouped(
            parent.result,
            ideas=generation.ideas,
            parent_research_run_id=str(parent.pk),
            llm_output_validated=generation.validated,
        )
        return ResearchOutcome(
            RunStatus.SAVED_DATA,
            data,
            generation.mode,
            model=generation.model,
            error=generation.error,
        )

    def _page(
        self, project: Project, query: str, days: int, operation_id: UUID, started: float
    ) -> QueryPage:
        """Fetch one query page unless the fetch window has closed; runs on a worker."""
        if self._timer() - started > FETCH_CUTOFF_SECONDS:
            return QueryPage.failed(query, self._deadline())
        try:
            fetched = self.source.research_page(
                project, query, days, refresh=False, operation_id=operation_id
            )
        except DomainError as error:
            return QueryPage.failed(query, error)
        return QueryPage.fetched(query, fetched)

    def _generate(
        self,
        project: Project,
        brief: BriefRevision,
        queries: Sequence[str],
        sample: ResearchSample,
        timeout_seconds: float,
    ) -> IdeaGeneration:
        """Ask the model for ideas over the sample and keep the valid ones.

        An empty sample or an exhausted deadline skips the model; a model or
        validation failure is recorded, not raised, so the paid sample is kept.
        """
        if not sample.videos:
            return IdeaGeneration(
                GenerationMode.NOT_RUN,
                error="INSUFFICIENT_DATA: No videos in the window to research.",
            )
        if timeout_seconds <= 0:
            error = self._deadline()
            return IdeaGeneration(GenerationMode.FAILED, error=f"{error.code}: {error.message}")
        track: JsonObject = {"title": project.title, "artist": project.artist}
        allowed = [project.title, project.artist, *queries, *self._brief_texts(brief)]
        try:
            result = self.generator.generate(
                sample.llm_context(track=track, brief=brief.data),
                ResearchCopy,
                task="research",
                timeout_seconds=timeout_seconds,
            )
            ideas = IdeaValidator(sample, allowed).validate(result.copy)
        except DomainError as error:
            return IdeaGeneration(GenerationMode.FAILED, error=f"{error.code}: {error.message}")
        return IdeaGeneration(GenerationMode.OLLAMA, sample.materialize(ideas), model=result.model)

    @staticmethod
    def _brief_texts(brief: BriefRevision) -> list[str]:
        """Return the brief texts that confirm names the ideas may use."""
        data = brief.data
        return [data["genre"], data["freeText"], *data["keywords"]]

    @staticmethod
    def _latest_brief(project: Project) -> BriefRevision:
        """Return the project's latest brief; raise VALIDATION_ERROR without one."""
        brief = project.briefs.order_by("-version").first()
        if brief is None:
            invalid("Confirm a brief before researching ideas.")
        return brief

    @staticmethod
    def _deadline() -> DomainError:
        """Return the error recorded for steps skipped after the time budget ran out."""
        return DomainError(
            "DEADLINE_EXCEEDED", "The research time budget ran out before this step."
        )
