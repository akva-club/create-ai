"""Idea research run lifecycle: start, final state and the operation's charged credits."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from django.utils import timezone

from backend.core.briefs.models import BriefRevision
from backend.core.common.types import JsonObject
from backend.core.errors import DomainError
from backend.core.integrations.scrapecreators.ledger import ChargeReader
from backend.core.projects.models import Project
from backend.core.research.models import IdeaResearchRun


class RunStatus:
    """Lifecycle statuses set by the recorder and the regroup operation."""

    RUNNING = "RUNNING"
    FAILED = "FAILED"
    SAVED_DATA = "SAVED_DATA"
    # A run in these statuses saved no sample; its public data is null.
    WITHOUT_DATA = frozenset({RUNNING, FAILED})


class GenerationMode:
    """How the ideas of a run were produced."""

    NOT_RUN = "NOT_RUN"
    OLLAMA = "OLLAMA"
    FAILED = "FAILED"


@dataclass(frozen=True)
class ResearchOutcome:
    """Final state of a research run."""

    status: str
    data: JsonObject
    generation_mode: str
    model: str = ""
    error: str = ""


class ResearchRunRecorder:
    """Create RUNNING research runs and save exactly one final state for each."""

    def __init__(self, charges: ChargeReader, clock: Callable[[], datetime] = timezone.now) -> None:
        """Bind the charge reader and the clock."""
        self.charges = charges
        self._clock = clock

    def start(
        self,
        project: Project,
        brief: BriefRevision,
        queries: Sequence[str],
        days: int,
        operation_id: UUID,
        *,
        parent: IdeaResearchRun | None = None,
    ) -> IdeaResearchRun:
        """Create a RUNNING run whose ID is the operation ID."""
        return IdeaResearchRun.objects.create(
            id=operation_id,
            project=project,
            brief=brief,
            queries=list(queries),
            days=days,
            parent_run=parent,
        )

    def complete(
        self, run: IdeaResearchRun, build: Callable[[], ResearchOutcome]
    ) -> IdeaResearchRun:
        """Save the outcome of ``build``; save FAILED and re-raise when it fails.

        A failure other than DomainError also leaves the run FAILED.
        """
        try:
            self._finish(run, build())
        except DomainError as error:
            failure = ResearchOutcome(
                RunStatus.FAILED, {}, GenerationMode.NOT_RUN, error=f"{error.code}: {error.message}"
            )
            self._finish(run, failure)
            raise
        finally:
            IdeaResearchRun.objects.filter(pk=run.pk, status=RunStatus.RUNNING).update(
                status=RunStatus.FAILED,
                error="INTERNAL_ERROR: Idea research did not complete.",
                finished_at=self._clock(),
            )
        run.refresh_from_db()
        return run

    def _finish(self, run: IdeaResearchRun, outcome: ResearchOutcome) -> None:
        """Write the final state and charged credits of a running run."""
        IdeaResearchRun.objects.filter(pk=run.pk, status=RunStatus.RUNNING).update(
            status=outcome.status,
            result=outcome.data,
            generation_mode=outcome.generation_mode,
            model=outcome.model,
            error=outcome.error,
            credits=self.charges.charged(run.pk),
            finished_at=self._clock(),
        )
