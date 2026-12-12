"""Validate saved TikTok pages and select brief-scoped examples for generation."""

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated

from pydantic import Field, TypeAdapter, ValidationError

from backend.core.briefs.models import BriefRevision
from backend.core.common.text import normalize_text
from backend.core.common.types import JsonObject
from backend.core.creators.models import DataSnapshot
from backend.core.errors import DomainError
from backend.core.integrations.scrapecreators.parsing import ResponseParser
from backend.core.marketing.contracts import (
    EXAMPLE_BYTES,
    EXAMPLES_PER_SOURCE,
    TopicSearch,
    TrendSearch,
    TrendVideo,
)
from backend.core.marketing.models import MarketingTrend
from backend.core.research.redaction import redact
from backend.core.videos.metrics import VideoCollection, format_timestamp, parse_timestamp

parse_search = TypeAdapter(TrendSearch)
parse_videos = TypeAdapter(
    Annotated[list[TrendVideo], Field(max_length=ResponseParser.MAX_VIDEOS_PER_PAGE)]
)


class InvalidTrend(DomainError):
    """Report a damaged page separately from a successful empty search."""

    def __init__(self) -> None:
        """Keep validation details private and leave retrying to the user."""
        super().__init__("INVALID_TREND", "This TikTok sample is unavailable. Try again later.")


@dataclass(frozen=True)
class TrendSample:
    """One validated, deduplicated page at its original retrieval time."""

    row: MarketingTrend
    search: TrendSearch
    retrieved: datetime
    posts: VideoCollection

    @classmethod
    def read(cls, row: MarketingTrend, brief: BriefRevision) -> "TrendSample":
        """Reject foreign, malformed or mismatched snapshots before saving or presenting them."""
        snapshot = row.snapshot
        if (
            row.brief_id != brief.pk
            or snapshot.project_id != brief.project_id
            or not isinstance(snapshot.data, dict)
            or not isinstance(snapshot.provenance, dict)
        ):
            raise InvalidTrend()
        try:
            search = parse_search.validate_python(row.search)
            videos = parse_videos.validate_python(snapshot.data.get("videos"))
            retrieved = parse_timestamp(snapshot.provenance.get("retrievedAt"))
            topic = isinstance(search, TopicSearch)
            if retrieved is None or snapshot.kind != (
                DataSnapshot.Kind.RESEARCH if topic else DataSnapshot.Kind.TRENDING
            ):
                raise InvalidTrend()
            if any(
                v.published_at is not None and parse_timestamp(v.published_at) is None
                for v in videos
            ):
                raise InvalidTrend()
            posts = VideoCollection(v.model_dump(by_alias=True) for v in videos).unique()
            if isinstance(search, TopicSearch):
                posts = posts.within(retrieved, search.days).videos
        except (ValidationError, OverflowError) as error:
            raise InvalidTrend() from error
        return cls(row, search, retrieved, posts)

    def present(self) -> JsonObject:
        """Expose the allowlisted sample, keeping the provider's feed order intact."""
        return {
            "id": str(self.row.pk),
            "search": self.search.model_dump(mode="json"),
            "retrievedAt": format_timestamp(self.retrieved),
            "cached": self.row.cached,
            "creditsCharged": self.row.credits,
            "videos": list(self.posts.snapshots()),
        }


@dataclass(frozen=True)
class TrendEvidence:
    """Latest page per source, with any damaged page isolated from the other tools."""

    samples: list[TrendSample]
    damaged: bool

    @classmethod
    def read(cls, brief: BriefRevision) -> "TrendEvidence":
        """Load only this revision's latest topic and feed without contacting the provider."""
        latest = (
            MarketingTrend.objects.filter(brief=brief, snapshot__project_id=brief.project_id)
            .select_related("snapshot")
            .order_by("search__source", "-created_at", "-id")
            .distinct("search__source")
        )
        samples = []
        damaged = False
        for row in latest:
            try:
                samples.append(TrendSample.read(row, brief))
            except InvalidTrend:
                damaged = True
        samples.sort(key=lambda sample: sample.row.created_at, reverse=True)
        return cls(samples, damaged)

    def examples(self) -> list[str]:
        """Select distinct, redacted excerpts in stable source order, independent of cache hits."""
        excerpts: list[str] = []
        seen: set[str] = set()
        for sample in sorted(self.samples, key=lambda s: s.search.source, reverse=True):
            posts = list(sample.posts)
            if isinstance(sample.search, TopicSearch):
                posts.sort(
                    key=lambda p: (int(p.data["likes"] or "-1"), int(p.data["views"] or "-1")),
                    reverse=True,
                )
            selected = 0
            for post in posts:
                text = (
                    " ".join(redact(post.caption).split())
                    .encode()[:EXAMPLE_BYTES]
                    .decode(errors="ignore")
                )
                key = normalize_text(text)
                if not key or key in seen:
                    continue
                seen.add(key)
                excerpts.append(text)
                selected += 1
                if selected == EXAMPLES_PER_SOURCE:
                    break
        return excerpts


def example_digest(examples: list[str]) -> str:
    """Identify changes to model-visible examples without retaining raw posts in a plan."""
    return hashlib.sha256(json.dumps(examples).encode()).hexdigest() if examples else ""
