"""Creator matches and search results assembled from provider snapshots."""

from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass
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
RESULT_KEYS = ("matches", "references", "partialErrors", "provenance")


def is_inactive(match: Mapping[str, JsonValue]) -> bool:
    """Return True when the video page was read and has no video from the score window.

    A failed or private video page leaves activity unknown, which is not inactive.
    Derived from saved fields, so runs saved before this rule are classified too.
    """
    return match.get("videoProvenance") is not None and not match.get("videos")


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

    def record(self, snapshot: FetchedSnapshot) -> None:
        """Record whether a snapshot used by this run came from the cache."""
        self._cached.append(snapshot.cached)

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
        values = (self.matches, self.references, self.partial_errors, self.provenance)
        return dict(zip(RESULT_KEYS, values, strict=True))


@dataclass(frozen=True)
class SavedSearch:
    """Read and derive from the stored result of a completed search run."""

    result: JsonObject

    @property
    def creator_ids(self) -> set[str]:
        """Return the IDs of the creators matched by the run."""
        return {str(match["creatorId"]) for match in self.result["matches"]}

    @property
    def search_snapshot_id(self) -> str:
        """Return the ID of the creator search snapshot the run started from."""
        return str(self.result["provenance"]["snapshotId"])

    def replacing(self, match: JsonObject) -> JsonObject:
        """Return a copy of the result with the same creator's match replaced."""
        copy = {key: deepcopy(self.result[key]) for key in RESULT_KEYS}
        copy["matches"] = [
            match if saved["creatorId"] == match["creatorId"] else saved
            for saved in copy["matches"]
        ]
        return copy
