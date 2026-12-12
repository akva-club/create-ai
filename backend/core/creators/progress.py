"""Live stage counters of a running creator search, readable while it runs."""

import threading
from uuid import UUID

from backend.core.common.models import OperationLock
from backend.core.common.types import Actor, Identifier, JsonObject
from backend.core.creators.matches import SearchStatus
from backend.core.creators.models import SearchRun
from backend.core.integrations.scrapecreators.ledger import ChargeReader
from backend.core.projects.services import owned

PROGRESS_KEY = "progress"


class SearchStage:
    """Search stages in execution order."""

    SEARCH = "SEARCH"
    ENRICH = "ENRICH"
    REFERENCES = "REFERENCES"


class SearchProgress:
    """Stage counters of one search, saved on its RUNNING run after every change.

    Thread-safe: enrichment workers report concurrently. Writes touch only a run
    that is still RUNNING, so they never overwrite the final result.
    """

    def __init__(self, run_id: UUID) -> None:
        """Start at the provider search stage with no candidates."""
        self.run_id = run_id
        self.stage = SearchStage.SEARCH
        self.candidates = 0
        self.profiles = 0
        self.enriched = 0
        self._lock = threading.Lock()

    def payload(self) -> JsonObject:
        """Return the public counters."""
        return {
            "stage": self.stage,
            "candidates": self.candidates,
            "profiles": self.profiles,
            "enriched": self.enriched,
        }

    def start(self) -> None:
        """Save the initial stage."""
        with self._lock:
            self._save()

    def found(self, candidates: int) -> None:
        """Enter enrichment with ``candidates`` creators to read."""
        with self._lock:
            self.stage = SearchStage.ENRICH
            self.candidates = candidates
            self._save()

    def profile_read(self) -> None:
        """Count one finished profile step, whatever its outcome."""
        with self._lock:
            self.profiles += 1
            self._save()

    def candidate_read(self) -> None:
        """Count one candidate whose enrichment finished, whatever its outcome."""
        with self._lock:
            self.enriched += 1
            self._save()

    def references(self) -> None:
        """Enter the reference video stage."""
        with self._lock:
            self.stage = SearchStage.REFERENCES
            self._save()

    def _save(self) -> None:
        """Write the counters onto the run while it is RUNNING; caller holds the lock."""
        SearchRun.objects.filter(pk=self.run_id, status=SearchStatus.RUNNING).update(
            result={PROGRESS_KEY: self.payload()}
        )


def search_progress(
    user: Actor, project_id: Identifier, charges: ChargeReader
) -> JsonObject | None:
    """Return the project's search in progress with its live charge, or None.

    Only a run whose operation still holds the project lock counts, so a run left
    RUNNING by a crash is never reported as active.
    """
    project = owned(user, project_id)
    lock = OperationLock.objects.filter(key=f"project:{project.id}").first()
    if lock is None:
        return None
    run = SearchRun.objects.filter(
        pk=lock.operation_id, project=project, status=SearchStatus.RUNNING
    ).first()
    if run is None or PROGRESS_KEY not in run.result:
        return None
    return {
        **run.result[PROGRESS_KEY],
        "searchRunId": str(run.id),
        "query": run.query,
        "startedAt": run.created_at.isoformat(),
        "creditsCharged": charges.charged(run.pk),
    }
