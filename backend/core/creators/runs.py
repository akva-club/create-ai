"""Search run lifecycle: start, final state and the operation's charged credits."""

from collections.abc import Callable
from datetime import datetime
from typing import Protocol
from uuid import UUID

from django.utils import timezone

from backend.core.briefs.models import BriefRevision
from backend.core.common.types import JsonObject
from backend.core.creators.matches import SearchStatus
from backend.core.creators.models import SearchRun
from backend.core.errors import DomainError
from backend.core.projects.models import Project

type Outcome = tuple[str, JsonObject]


class ChargeReader(Protocol):
    """Credits charged for one operation."""

    def charged(self, operation_id: UUID) -> int:
        """Return the credits charged for ``operation_id``."""
        ...


class SearchRunRecorder:
    """Create RUNNING search runs and save exactly one final state for each."""

    def __init__(self, charges: ChargeReader, clock: Callable[[], datetime] = timezone.now) -> None:
        """Bind the charge reader and the clock."""
        self.charges = charges
        self._clock = clock

    def start(
        self, project: Project, brief: BriefRevision, query: str, operation_id: UUID
    ) -> SearchRun:
        """Create a RUNNING run whose ID is the operation ID."""
        return SearchRun.objects.create(id=operation_id, project=project, brief=brief, query=query)

    def complete(self, run: SearchRun, build: Callable[[], Outcome]) -> SearchRun:
        """Save the outcome of ``build``; save FAILED and re-raise when it fails.

        A failure other than DomainError also leaves the run FAILED.
        """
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
            credits=self.charges.charged(run.pk),
            finished_at=self._clock(),
        )
