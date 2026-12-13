"""Select recent video authors and check observed activity against search limits."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from backend.core.common.text import word_tokens
from backend.core.common.types import JsonObject
from backend.core.integrations.scrapecreators.requests import HANDLE_PATTERN, OperationCosts
from backend.core.projects.models import Project
from backend.core.videos.metrics import VideoCollection, VideoRecord, parse_counter


class SearchFilters(BaseModel):
    """Persist the exact eligibility thresholds for later metric refreshes."""

    model_config = ConfigDict(
        extra="forbid", strict=True, frozen=True, alias_generator=to_camel, populate_by_name=True
    )
    active_days: int = Field(default=14, ge=1, le=30)
    min_posts: int = Field(default=3, ge=1, le=10)
    min_followers: int = Field(default=1000, ge=0, le=1_000_000_000)
    min_views: int = Field(default=500, ge=0, le=1_000_000_000)
    min_er_percent: float = Field(default=2, ge=0, le=100)
    exclude_seen: bool = False
    expanded: bool = False

    @property
    def limit(self) -> int:
        """Return the maximum provider charge authorized by this search."""
        return OperationCosts.EXPANDED_SEARCH if self.expanded else OperationCosts.SEARCH

    def profile_reason(self, profile: JsonObject) -> str | None:
        """Reject a missing or insufficient follower count before buying a video page."""
        followers = parse_counter(profile.get("followerCount"))
        if self.min_followers and followers is None:
            return "Follower count unavailable"
        if followers is not None and followers < self.min_followers:
            return f"Fewer than {self.min_followers:,} followers"
        return None

    def reasons(self, match: JsonObject, now: datetime, source_caption: str) -> list[str]:
        """Return every failed activity or quality test, keeping unknown metrics distinct."""
        profile = self.profile_reason(match["profile"])
        reasons = [profile] if profile else []
        if any(
            v.get("creatorId") not in (None, match["profile"]["providerId"])
            for v in match["videos"]
        ):
            return [*reasons, "Video author identity changed"]
        posts = VideoCollection(match["videos"])
        if not len(posts):
            return [*reasons, "No dated posts in the last 30 days"]
        topics = match["matchedDirections"]
        if len(topics) == 1 and not any(
            topic_overlap(topics[0], caption)
            for caption in (source_caption, *(post.caption for post in posts))
        ):
            reasons.append("No matching topic in recent captions")
        if not len(posts.within(now, self.active_days).videos):
            reasons.append(f"No posts in the last {self.active_days} days")
        if len(posts) < self.min_posts:
            reasons.append(f"Fewer than {self.min_posts} posts in 30 days")
        views, er = match["medianViews"], match["medianEr"]
        if self.min_views:
            if views is None:
                reasons.append("Median views unavailable")
            elif Decimal(views) < self.min_views:
                reasons.append(f"Median views below {self.min_views:,}")
        if self.min_er_percent:
            if er is None:
                reasons.append("Fewer than 3 posts with engagement data")
            elif Decimal(str(er)) * 100 < Decimal(str(self.min_er_percent)):
                reasons.append(f"Engagement below {self.min_er_percent:g}%")
        return reasons


@dataclass(frozen=True)
class Candidate:
    """One identifiable author and the most relevant video that led to their profile."""

    provider_id: str
    handle: str
    video: JsonObject
    topics: list[str]


def seen_creators(project: Project) -> set[str]:
    """Read only the provider IDs checked in this project's previous runs."""
    seen: set[str] = set()
    for matches, excluded in project.searches.values_list(
        "result__matches", "result__excluded"
    ).iterator():
        seen.update(m["profile"]["providerId"] for m in matches or [])
        seen.update(e["providerId"] for e in excluded or [] if e.get("providerId"))
    return seen


def topic_overlap(topic: str, caption: str) -> float:
    """Compare topic words and compact hashtags while ignoring common filler."""
    words = word_tokens(topic) - {"a", "an", "the", "of", "for", "in", "on", "with", "and", "to"}
    tokens = word_tokens(caption)
    if "".join(topic.lower().split()) in tokens:
        return 1.0
    return len(words & tokens) / max(1, len(words))


def relevance(video: JsonObject) -> tuple[float, int, str]:
    """Prioritize caption overlap and repeated discovery, then reach and recency."""
    queries = video["matchedQueries"]
    overlap = max(topic_overlap(q, video["caption"]) for q in queries)
    return overlap + 0.2 * (len(queries) - 1), VideoRecord(video).views or 0, video["publishedAt"]


def rank_authors(videos: list[JsonObject]) -> list[Candidate]:
    """Rank unique authors with a valid ID and a handle from our canonical TikTok URL."""
    authors: dict[str, Candidate] = {}
    handles: set[str] = set()
    for video in sorted(videos, key=relevance, reverse=True):
        provider_id = video.get("creatorId")
        path = urlsplit(video["url"]).path
        handle = path.removeprefix("/@").partition("/")[0]
        if not provider_id or not HANDLE_PATTERN.fullmatch(handle):
            continue
        if provider_id in authors:
            topics = authors[provider_id].topics
            topics.extend(q for q in video["matchedQueries"] if q not in topics)
        elif handle.casefold() not in handles:
            authors[provider_id] = Candidate(
                provider_id, handle, video, list(video["matchedQueries"])
            )
            handles.add(handle.casefold())
    return sorted(authors.values(), key=lambda c: len(c.topics), reverse=True)
