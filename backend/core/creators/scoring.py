"""content-v1 creator fit score from keyword coverage and recent engagement."""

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
    score_version: str = "content-v1"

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
    """content-v1: keyword coverage plus capped median engagement rate."""

    VERSION = "content-v1"
    FORMULA = "round(100 * (0.7 * keywordCoverage + 0.3 * min(medianEr / 0.10, 1)), 1)"
    KEYWORD_WEIGHT = Fraction(7, 10)
    ER_WEIGHT = Fraction(3, 10)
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

    @classmethod
    def total(cls, coverage: Fraction, median_er: Fraction | None) -> float:
        """Return the weighted score on a 0-100 scale with one decimal."""
        weighted = cls.KEYWORD_WEIGHT * coverage + cls.ER_WEIGHT * cls.er_component(median_er)
        return round_half_up(100 * weighted)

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
    ) -> CreatorScore:
        """Match keywords against the bio and every received caption; ER uses the window."""
        received = VideoCollection(videos).unique()
        coverage = Keywords(keywords).coverage([bio, *(r.caption for r in received)])
        sample = self.sample(videos, now).videos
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
        return CreatorScore(
            content_fit_score=self.total(coverage.coverage, median),
            score_breakdown={
                "keywordCoverage": float(coverage.coverage),
                "matchedKeywords": list(coverage.matched),
                "keywords": list(coverage.keywords),
                "erComponent": float(self.er_component(median)),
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
