"""Score creator fit from recent activity, content, reach and collaboration signals."""

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from fractions import Fraction

from pydantic import JsonValue

from backend.core.common.text import Keywords
from backend.core.common.types import JsonObject
from backend.core.videos.metrics import (
    WARNING_INSUFFICIENT_SAMPLE,
    VideoCollection,
    WindowSelection,
    median_fraction,
    round_half_up,
)

WARNING_VIDEO_PAGE_INCOMPLETE = "VIDEO_PAGE_INCOMPLETE"
WARNING_AUDIENCE_UNVERIFIED = "AUDIENCE_UNVERIFIED"


@dataclass(frozen=True)
class CreatorScore:
    """Analytics fields of one creator match."""

    content_fit_score: float
    score_breakdown: JsonObject
    median_er: float | None
    median_views: str | None
    sample_size: int
    sample_from: str | None
    sample_to: str | None
    warnings: list[str] = field(default_factory=list)
    score_version: str = "content-v2"

    def as_dto(self) -> JsonObject:
        """Return the analytics fields of ``CreatorMatch``."""
        return {
            "contentFitScore": self.content_fit_score,
            "scoreVersion": self.score_version,
            "scoreBreakdown": self.score_breakdown,
            "medianEr": self.median_er,
            "medianViews": self.median_views,
            "sampleSize": self.sample_size,
            "sampleFrom": self.sample_from,
            "sampleTo": self.sample_to,
            "warnings": list(self.warnings),
        }


class ContentScorer:
    """Six bounded components measured from the latest public profile and posts."""

    VERSION = "content-v2"
    FORMULA = (
        "35 topic + 20 active weeks + 15 median views + 15 engagement + 10 consistency + 5 contact"
    )
    CONTACT = re.compile(
        r"\b(?:collabs?|collaborations?|bookings?|business inquir(?:y|ies))\b|"
        r"[\w.+-]+@[\w.-]+\.\w+",
        re.I,
    )
    ER_REFERENCE = Fraction(1, 10)
    WINDOW_DAYS = 30
    MAX_VIDEOS = 10
    MIN_SAMPLE = 3

    @classmethod
    def er_component(cls, median_er: Fraction | None) -> Fraction:
        """Return min(medianEr / 0.10, 1), or zero when the median is unknown."""
        if median_er is None:
            return Fraction(0)
        return min(median_er / cls.ER_REFERENCE, Fraction(1))

    def sample(self, videos: Iterable[Mapping[str, JsonValue]], now: datetime) -> WindowSelection:
        """Return up to 10 newest unique videos from the last 30 days."""
        window = VideoCollection(videos).unique().within(now, self.WINDOW_DAYS)
        return WindowSelection(
            window.videos.head(self.MAX_VIDEOS),
            window.excluded_unknown_date,
            window.excluded_outside_window,
        )

    def page_covers_window(
        self, videos: Sequence[Mapping[str, JsonValue]], returned_count: int, now: datetime
    ) -> bool:
        """Return True when one page holds every video the score could use."""
        selection = self.sample(videos, now)
        return (
            returned_count == 0
            or selection.excluded_outside_window > 0
            or len(selection.videos) >= self.MAX_VIDEOS
        )

    def score(
        self,
        *,
        bio: str,
        videos: Sequence[Mapping[str, JsonValue]],
        keywords: Iterable[str],
        now: datetime,
        audience_verified: bool = False,
        video_page_complete: bool = False,
        topics: Sequence[str] = (),
    ) -> CreatorScore:
        """Score only in-window posts. A topic hit is evidence from the source video."""
        sample = self.sample(videos, now).videos
        coverage = Keywords([*topics, *keywords]).coverage([bio, *(r.caption for r in sample)])
        engagement = sample.engagement(self.MIN_SAMPLE)
        sample_from, sample_to = sample.engagement_dates()
        warnings = []
        if not engagement.sufficient:
            warnings.append(WARNING_INSUFFICIENT_SAMPLE)
        if not video_page_complete:
            warnings.append(WARNING_VIDEO_PAGE_INCOMPLETE)
        if not audience_verified:
            warnings.append(WARNING_AUDIENCE_UNVERIFIED)
        median = engagement.median_er
        weeks = {(now - r.published_at).days // 7 for r in sample if r.published_at}
        views = sorted(Fraction(r.views) for r in sample if r.views is not None)
        typical = median_fraction(views) or Fraction(0)
        consistent = (
            views[len(views) // 4] / typical if typical and len(views) >= 3 else Fraction(0)
        )
        topic = coverage.coverage
        if topics:
            topic = (
                Fraction(1, 2) + max(coverage.coverage, Fraction(min(len(topics) - 1, 2), 2)) / 2
            )
        regular = min(Fraction(len(weeks), 4), 1)
        reach = min(typical / 10000, 1)
        contact = bool(self.CONTACT.search(bio))
        total = (
            35 * topic
            + 20 * regular
            + 15 * reach
            + 15 * self.er_component(median)
            + 10 * consistent
            + 5 * contact
        )
        return CreatorScore(
            content_fit_score=round_half_up(total),
            score_breakdown={
                "keywordCoverage": float(coverage.coverage),
                "matchedKeywords": list(coverage.matched),
                "keywords": list(coverage.keywords),
                "erComponent": float(self.er_component(median)),
                "topicComponent": float(topic),
                "activeWeeks": len(weeks),
                "reachComponent": float(reach),
                "consistency": float(consistent),
                "contactSignal": contact,
                "formula": self.FORMULA,
            },
            median_er=float(median) if median is not None else None,
            median_views=sample.median_views(),
            sample_size=engagement.sample_size,
            sample_from=sample_from,
            sample_to=sample_to,
            warnings=warnings,
            score_version=self.VERSION,
        )
