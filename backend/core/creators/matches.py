"""Creator matches and search results assembled from provider snapshots."""

from collections.abc import Mapping, Sequence
from datetime import datetime

from pydantic import JsonValue

from backend.core.api.serialization import project_shape
from backend.core.api.shapes import PROFILE, VIDEO
from backend.core.common.types import JsonObject
from backend.core.creators.models import Creator
from backend.core.creators.scoring import ContentScorer
from backend.core.errors import DomainError
from backend.core.integrations.scrapecreators.snapshots import FetchedSnapshot

AUDIENCE_VERIFIED = "PROVIDER_ESTIMATE"
AUDIENCE_UNKNOWN = "UNKNOWN"


class SearchStatus:
    """Lifecycle and data-freshness states of a search run."""

    RUNNING = "RUNNING"
    LIVE = "LIVE"
    CACHED = "CACHED"
    MIXED = "MIXED"
    PARTIAL = "PARTIAL"
    EMPTY = "EMPTY"
    FAILED = "FAILED"


class MatchAssembler:
    """Score one creator and build its public CreatorMatch from saved snapshots."""

    def __init__(self, scorer: ContentScorer) -> None:
        """Bind the content-fit scorer."""
        self.scorer = scorer

    def match(
        self,
        creator: Creator,
        profile: FetchedSnapshot,
        videos: FetchedSnapshot | None,
        *,
        search_snapshot_id: str,
        keywords: Sequence[str],
        audience_verified: bool,
        now: datetime,
    ) -> JsonObject:
        """Return the CreatorMatch; ``videos`` is None when the video page failed."""
        page: Sequence[Mapping[str, JsonValue]] = videos.snapshot.data["videos"] if videos else []
        bio = profile.snapshot.data.get("bio")
        score = self.scorer.score(
            bio=bio if isinstance(bio, str) else "",
            videos=page,
            keywords=keywords,
            now=now,
            audience_verified=audience_verified,
            video_page_complete=videos is not None
            and self.scorer.page_covers_window(page, videos.snapshot.data["returnedCount"], now),
        )
        evidence = [search_snapshot_id, str(profile.snapshot.pk)]
        shown: list[JsonObject] = []
        if videos is not None:
            evidence.append(str(videos.snapshot.pk))
            shown = [
                public_video(video, videos.provenance)
                for video in self.scorer.sample(page, now).videos.snapshots()
            ]
        return {
            "creatorId": str(creator.pk),
            "profile": project_shape(
                {**profile.snapshot.data, "provenance": profile.provenance}, PROFILE
            ),
            "videos": shown,
            "videoProvenance": videos.provenance if videos else None,
            **score.as_dto(),
            "audienceVerification": AUDIENCE_VERIFIED if audience_verified else AUDIENCE_UNKNOWN,
            "evidenceIds": evidence,
        }


def public_video(video: Mapping[str, JsonValue], provenance: JsonObject) -> JsonObject:
    """Return a stored video with its snapshot provenance in the public shape."""
    shaped = project_shape({**video, "provenance": provenance}, VIDEO)
    if not isinstance(shaped, dict):
        raise DomainError("INVALID_STORED_DATA", "A stored video must be an object.")
    return shaped


class SearchResult:
    """One run's matches, references and partial errors, and the status they imply."""

    def __init__(self, search: FetchedSnapshot, found: int) -> None:
        """Start from the creator search page and the number of candidates it offered."""
        self.provenance = search.provenance
        self.search_snapshot_id = str(search.snapshot.pk)
        self.found = found
        self.matches: list[JsonObject] = []
        self.references: list[JsonObject] = []
        self.partial_errors: list[JsonObject] = []
        self._cached = [search.cached]

    def fetched(self, snapshot: FetchedSnapshot) -> FetchedSnapshot:
        """Record whether a snapshot came from the cache and return it."""
        self._cached.append(snapshot.cached)
        return snapshot

    def fail(
        self, error: DomainError, *, handle: str | None = None, query: str | None = None
    ) -> None:
        """Record a step that produced no data."""
        entry: JsonObject = {"code": error.code, "message": error.message}
        if handle is not None:
            entry["handle"] = handle
        if query is not None:
            entry["query"] = query
        self.partial_errors.append(entry)

    @property
    def status(self) -> str:
        """Return EMPTY, PARTIAL, CACHED, LIVE or MIXED."""
        if not self.found:
            return SearchStatus.EMPTY
        if self.partial_errors:
            return SearchStatus.PARTIAL
        if all(self._cached):
            return SearchStatus.CACHED
        if not any(self._cached):
            return SearchStatus.LIVE
        return SearchStatus.MIXED

    def payload(self) -> JsonObject:
        """Return the stored SearchRun result."""
        return {
            "matches": self.matches,
            "references": self.references,
            "partialErrors": self.partial_errors,
            "provenance": self.provenance,
        }
