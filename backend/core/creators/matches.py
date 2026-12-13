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
from backend.core.creators.selection import Candidate, SearchFilters
from backend.core.errors import DomainError
from backend.core.integrations.scrapecreators.snapshots import FetchedSnapshot

AUDIENCE_VERIFIED = "PROVIDER_ESTIMATE"
AUDIENCE_UNKNOWN = "UNKNOWN"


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
        videos: FetchedSnapshot,
        *,
        search_snapshot_id: str,
        keywords: Sequence[str],
        audience_verified: bool,
        now: datetime,
        topics: Sequence[str] = (),
        source_video_id: str | None = None,
    ) -> JsonObject:
        """Build a scored record from the creator's own video page and profile."""
        page: Sequence[Mapping[str, JsonValue]] = videos.snapshot.data["videos"]
        bio = profile.snapshot.data.get("bio")
        score = self.scorer.score(
            bio=bio if isinstance(bio, str) else "",
            videos=page,
            keywords=keywords,
            topics=topics,
            now=now,
            audience_verified=audience_verified,
            video_page_complete=self.scorer.page_covers_window(
                page, videos.snapshot.data["returnedCount"], now
            ),
        )
        evidence = [search_snapshot_id, str(profile.snapshot.pk), str(videos.snapshot.pk)]
        shown = [
            public_video(video, videos.provenance)
            for video in self.scorer.sample(page, now).videos.snapshots()
        ]
        return {
            "creatorId": str(creator.pk),
            "matchedDirections": list(topics),
            "sourceVideoId": source_video_id,
            "profile": project_shape(
                {**profile.snapshot.data, "provenance": profile.provenance}, PROFILE
            ),
            "videos": shown,
            "videoProvenance": videos.provenance,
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

    def __init__(
        self,
        pages: Sequence[FetchedSnapshot],
        filters: SearchFilters,
        authors: Sequence[Candidate],
        videos: list[JsonObject],
        skipped_count: int,
    ) -> None:
        """Keep bounded campaign references and separate exclusions from selectable matches."""
        self.provenance = pages[0].provenance
        self.filters = filters
        self.matches: list[JsonObject] = []
        self.excluded: list[JsonObject] = []
        self.partial_errors: list[JsonObject] = []
        self._cached = [page.cached for page in pages]
        self.stats = {
            "videoCount": len(videos),
            "creatorCount": len(authors),
            "skippedCount": skipped_count,
            "pageCount": len(pages),
        }
        self.sources: dict[str, JsonObject] = {}
        self.videos = videos

    def add(self, candidate: Candidate, match: JsonObject, now: datetime) -> None:
        """Keep evidence for each match and explain every quality exclusion."""
        reasons = self.filters.reasons(match, now, candidate.video["caption"])
        if reasons:
            self.exclude(candidate, reasons)
        else:
            self.matches.append(match)
            self.sources[candidate.video["providerVideoId"]] = candidate.video

    def exclude(self, candidate: Candidate, reasons: list[str]) -> None:
        """Retain a minimal record for reporting and future searches."""
        self.excluded.append(
            {"handle": candidate.handle, "providerId": candidate.provider_id, "reasons": reasons}
        )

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
        if self.partial_errors:
            return SearchStatus.PARTIAL
        if not self.matches:
            return SearchStatus.EMPTY
        if all(self._cached):
            return SearchStatus.CACHED
        if not any(self._cached):
            return SearchStatus.LIVE
        return SearchStatus.MIXED

    def payload(self) -> JsonObject:
        """Return the stored SearchRun result."""
        references = dict(self.sources)
        for video in self.videos:
            if len(references) >= 30:
                break
            references.setdefault(video["providerVideoId"], video)
        return {
            "matches": self.matches,
            "references": [public_video(v, v["provenance"]) for v in references.values()],
            "partialErrors": self.partial_errors,
            "provenance": self.provenance,
            "excluded": self.excluded,
            "discovery": self.stats,
            "filters": self.filters.model_dump(by_alias=True),
        }


@dataclass(frozen=True)
class SavedSearch:
    """Read and derive from the stored result of a completed search run."""

    result: JsonObject

    @property
    def creator_ids(self) -> set[str]:
        """Return the IDs of the creators matched by the run."""
        return {str(match["creatorId"]) for match in self.result["matches"]}

    def original(self, creator_id: str) -> JsonObject:
        """Return the creator's own search evidence for a metric refresh."""
        return next(m for m in self.result["matches"] if m["creatorId"] == creator_id)

    def replacing(self, match: JsonObject, now: datetime) -> JsonObject:
        """Retain search evidence and reapply the original filters to a refreshed author."""
        copy = deepcopy(self.result)
        filters = SearchFilters.model_validate(copy.get("filters", {}))
        source = next(
            (v for v in copy["references"] if v["providerVideoId"] == match["sourceVideoId"]), None
        )
        if match["sourceVideoId"] and source is None:
            raise DomainError("INVALID_STORED_DATA", "Missing discovery video.")
        reasons = filters.reasons(match, now, source["caption"] if source else "")
        if reasons:
            copy.setdefault("excluded", []).append(
                {
                    "handle": match["profile"]["handle"],
                    "providerId": match["profile"]["providerId"],
                    "reasons": reasons,
                }
            )
        copy["matches"] = [
            match if saved["creatorId"] == match["creatorId"] else saved
            for saved in copy["matches"]
            if not reasons or saved["creatorId"] != match["creatorId"]
        ]
        return copy
