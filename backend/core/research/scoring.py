"""idea-v1 research score from keyword coverage, freshness and relative views."""

import math
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from decimal import Decimal
from fractions import Fraction

from pydantic import JsonValue

from backend.core.common.text import Keywords
from backend.core.common.types import JsonObject
from backend.core.videos.metrics import VideoCollection, require_aware, round_half_up


class IdeaScorer:
    """idea-v1: keyword coverage, freshness and relative log views."""

    VERSION = "idea-v1"
    FORMULA = (
        "round(100 * (0.50 * keywordCoverage + 0.25 * freshness + 0.25 * relativeLogViews), 1)"
    )
    KEYWORD_WEIGHT = Fraction(1, 2)
    FRESHNESS_WEIGHT = Fraction(1, 4)
    VIEWS_WEIGHT = Fraction(1, 4)

    @staticmethod
    def freshness(age_days: float, window_days: int) -> float:
        """Return 1 - age / window, clamped to [0, 1]."""
        return min(1.0, max(0.0, 1 - age_days / window_days))

    @staticmethod
    def relative_log_views(views: int | None, max_views: int | None) -> float:
        """Return log1p(views) / log1p(maxViews); zero when either is unknown or zero."""
        if views is None or not max_views:
            return 0.0
        return math.log1p(views) / math.log1p(max_views)

    @classmethod
    def total(cls, coverage: Fraction, freshness: float, relative_views: float) -> float:
        """Return the weighted score on a 0-100 scale with one decimal."""
        weighted = (
            cls.KEYWORD_WEIGHT * coverage
            + cls.FRESHNESS_WEIGHT * Fraction(freshness)
            + cls.VIEWS_WEIGHT * Fraction(relative_views)
        )
        return round_half_up(100 * weighted)

    def score_videos(
        self,
        videos: Sequence[Mapping[str, JsonValue]],
        keywords: Iterable[str],
        now: datetime,
        window_days: int,
    ) -> list[JsonObject]:
        """Return metrics per video in input order; maxViews spans the whole sample.

        Raises ValueError when a video has no known publish date.
        """
        now = require_aware(now)
        matcher = Keywords(keywords)
        records = VideoCollection(videos).records
        max_views = max((r.views for r in records if r.views is not None), default=None)
        result: list[JsonObject] = []
        for record in records:
            published = record.published_at
            if published is None:
                raise ValueError("research videos need known publish dates")
            age = (now - published).total_seconds() / 86400
            fresh = self.freshness(age, window_days)
            relative = self.relative_log_views(record.views, max_views)
            coverage = matcher.coverage([record.caption])
            rate = record.engagement_rate
            result.append(
                {
                    "ageDays": age,
                    "researchScore": self.total(coverage.coverage, fresh, relative),
                    "erView": float(rate) if rate is not None else None,
                    "scoreBreakdown": {
                        "keywordCoverage": float(coverage.coverage),
                        "matchedKeywords": list(coverage.matched),
                        "freshness": fresh,
                        "relativeLogViews": relative,
                        "formula": self.FORMULA,
                    },
                }
            )
        return result

    @staticmethod
    def idea_score(video_scores: Sequence[float]) -> float:
        """Return the exact half-up mean of reference video scores."""
        if not video_scores:
            return 0.0
        total = sum((Fraction(Decimal(repr(score))) for score in video_scores), Fraction(0))
        return round_half_up(total / len(video_scores))
