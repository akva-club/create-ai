"""Reference videos for templates: a saved search sample ranked by views, read from the DB."""

from copy import deepcopy
from dataclasses import dataclass

from backend.core.common.types import Identifier, JsonObject
from backend.core.common.validation import identifier, invalid
from backend.core.creators.matches import SearchStatus
from backend.core.creators.models import SearchRun
from backend.core.projects.models import Project

REFERENCE_LIMIT = 10
REFERENCE_SCOPE = "SAVED_SEARCH_SAMPLE"
FINISHED = (SearchStatus.LIVE, SearchStatus.CACHED, SearchStatus.MIXED, SearchStatus.PARTIAL)


@dataclass(frozen=True)
class ReferenceSample:
    """Saved reference videos of one search run; ``ranked`` keeps those with a view count."""

    search: SearchRun | None
    ranked: list[JsonObject]
    sample_size: int

    @classmethod
    def of(cls, project: Project, search_run_id: Identifier | None) -> "ReferenceSample":
        """Read the given finished search, or the project's latest one; makes no provider calls.

        A project without a finished search has an empty sample. Raises VALIDATION_ERROR
        for a named run that is not a finished search of this project.
        """
        runs = SearchRun.objects.filter(project=project, status__in=FINISHED)
        if search_run_id is None:
            search = runs.order_by("-created_at").first()
        else:
            search = runs.filter(pk=identifier(search_run_id)).first()
            if search is None:
                invalid("Select a finished search of this project.")
        if search is None:
            return cls(None, [], 0)
        videos = search.result.get("references", [])
        if not isinstance(videos, list) or not all(isinstance(v, dict) for v in videos):
            invalid("Invalid saved references.")
        ranked = sorted(
            (video for video in videos if _views(video) is not None),
            key=lambda video: _views(video) or 0,
            reverse=True,
        )
        return cls(search, [deepcopy(video) for video in ranked], len(videos))

    def video(self, provider_video_id: str) -> JsonObject:
        """Return a ranked reference by its provider ID; raise VALIDATION_ERROR when absent."""
        found = next(
            (v for v in self.ranked if v.get("providerVideoId") == provider_video_id), None
        )
        if found is None:
            invalid("The reference video is absent from the saved search sample.")
        return deepcopy(found)

    def payload(self) -> JsonObject:
        """Return the public ReferenceOptions object with the top ranked videos."""
        return {
            "videos": [deepcopy(video) for video in self.ranked[:REFERENCE_LIMIT]],
            "sampleSize": self.sample_size,
            "rankedSampleSize": len(self.ranked),
            "rankingMetric": "VIEWS",
            "scope": REFERENCE_SCOPE,
            "searchRunId": str(self.search.pk) if self.search else None,
        }


def _views(video: JsonObject) -> int | None:
    """Return a saved video's view count, or None when the provider did not report one."""
    views = video.get("views")
    return int(views) if isinstance(views, str) and views.isdigit() else None
