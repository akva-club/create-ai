"""Run status and the ResearchData document of an idea research run."""

from collections.abc import Iterable, Sequence

from backend.core.common.types import JsonObject
from backend.core.integrations.scrapecreators.requests import ProviderRequest
from backend.core.research.sampling import MergedSample, QueryPage, ResearchSample
from backend.core.research.scoring import IdeaScorer
from backend.core.videos.metrics import format_timestamp

ASSUMPTIONS = (
    "TEXT_DESCRIPTIONS_ONLY",
    "SINGLE_SNAPSHOT",
    "QUERY_SAMPLE_NOT_MARKET",
    "PROTOTYPE_WEIGHTS",
)


class ResearchReport:
    """Derive the run status and assemble ResearchData."""

    @staticmethod
    def status(pages: Sequence[QueryPage], sample_size: int) -> str:
        """Return FAILED, PARTIAL, EMPTY, LIVE, CACHED or MIXED."""
        ok = [page for page in pages if page.ok]
        if not ok:
            return "FAILED"
        if len(ok) < len(pages):
            return "PARTIAL"
        if sample_size == 0:
            return "EMPTY"
        statuses = {page.status for page in ok}
        if statuses == {"API"}:
            return "LIVE"
        if statuses == {"CACHED"}:
            return "CACHED"
        return "MIXED"

    @staticmethod
    def data(
        *,
        merged: MergedSample,
        sample: ResearchSample,
        ideas: Sequence[JsonObject],
        pages: Sequence[QueryPage],
        days: int,
        scope: str = "QUERY_SAMPLE",
        llm_output_validated: bool = False,
        parent_research_run_id: str | None = None,
        extra_assumptions: Iterable[str] = (),
    ) -> JsonObject:
        """Return the ResearchData document of the run."""
        videos = sample.videos
        known_creators = {video.get("creatorId") for video in videos if video.get("creatorId")}
        return {
            "ideas": list(ideas),
            "videos": list(videos),
            "stats": {
                "returnedRecords": merged.returned_records,
                "duplicateRecords": merged.duplicate_records,
                "excludedUnknownDate": merged.excluded_unknown_date,
                "excludedOutsideWindow": merged.excluded_outside_window,
                "eligibleUniqueVideos": len(merged.eligible),
                "sampleSize": len(videos),
                "llmSampleSize": len(sample.visible),
                "knownCreatorCount": len(known_creators),
                "unknownCreatorCount": sum(1 for video in videos if not video.get("creatorId")),
            },
            "queryResults": [
                {
                    "query": page.query,
                    "status": page.status,
                    "returnedCount": page.page.returned_count if page.page else 0,
                    "provenance": page.provenance if page.ok else None,
                }
                for page in pages
            ],
            "partialErrors": list(merged.partial_errors),
            "windowStart": format_timestamp(merged.window_start),
            "windowEnd": format_timestamp(merged.window_end),
            "sourceTimeFilter": ProviderRequest.RESEARCH_DATE_POSTED[days],
            "scoreFormula": IdeaScorer.FORMULA,
            "scope": scope,
            "assumptions": [*ASSUMPTIONS, *extra_assumptions],
            "llmOutputValidated": llm_output_validated,
            "parentResearchRunId": parent_research_run_id,
        }

    @staticmethod
    def regrouped(
        parent: JsonObject,
        *,
        ideas: Sequence[JsonObject],
        parent_research_run_id: str,
        llm_output_validated: bool,
    ) -> JsonObject:
        """Return ResearchData of a regroup: the parent's sample and stats, new ideas."""
        return {
            **parent,
            "ideas": list(ideas),
            "scope": "SAVED_DATA",
            "llmOutputValidated": llm_output_validated,
            "parentResearchRunId": parent_research_run_id,
        }
