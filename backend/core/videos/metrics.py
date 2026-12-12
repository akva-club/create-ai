"""Exact metrics over normalized video snapshots: windows, engagement and medians."""

import math
import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from fractions import Fraction

from pydantic import JsonValue

WARNING_INSUFFICIENT_SAMPLE = "INSUFFICIENT_SAMPLE"

_DIGITS = re.compile(r"[0-9]+")


def parse_counter(value: object) -> int | None:
    """Return a non-negative integer counter, or None for unknown or invalid values."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, str) and _DIGITS.fullmatch(value):
        return int(value)
    return None


def parse_timestamp(value: object) -> datetime | None:
    """Return an aware UTC datetime from ISO-8601 text; naive or invalid values are None."""
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value:
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(UTC)


def format_timestamp(value: datetime) -> str:
    """Format an aware datetime as ISO-8601 UTC with a ``Z`` suffix."""
    text = value.astimezone(UTC).isoformat()
    return text[:-6] + "Z" if text.endswith("+00:00") else text


def require_aware(value: datetime) -> datetime:
    """Return the datetime in UTC; raise ValueError when it is naive."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("datetime must be timezone-aware")
    return value.astimezone(UTC)


def round_half_up(value: Fraction | int | float, digits: int = 1) -> float:
    """Round exactly, half away from zero, to the given number of decimal digits."""
    exact = Fraction(Decimal(repr(value))) if isinstance(value, float) else Fraction(value)
    scale = 10**digits
    rounded = math.floor(abs(exact) * scale + Fraction(1, 2))
    return math.copysign(rounded / scale, exact) if rounded else 0.0


def median_fraction(values: Sequence[Fraction]) -> Fraction | None:
    """Return the exact median, or None for an empty sequence."""
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def median_counter(values: Sequence[int]) -> str | None:
    """Return the exact median of counters as a decimal string, e.g. ``"123.5"``."""
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return str(ordered[middle])
    total = ordered[middle - 1] + ordered[middle]
    return str(total // 2) if total % 2 == 0 else f"{total // 2}.5"


class VideoRecord:
    """Typed read-only view over one normalized video snapshot."""

    def __init__(self, data: Mapping[str, JsonValue]) -> None:
        """Wrap the snapshot without copying or validating it."""
        self.data = data

    @property
    def video_id(self) -> str | None:
        """Return the provider video ID, or None when it is missing."""
        value = self.data.get("providerVideoId")
        return value if isinstance(value, str) and value else None

    @property
    def caption(self) -> str:
        """Return the caption, or an empty string when it is unknown."""
        value = self.data.get("caption")
        return value if isinstance(value, str) else ""

    @property
    def published_at(self) -> datetime | None:
        """Return the publish time in UTC, or None when it is unknown."""
        return parse_timestamp(self.data.get("publishedAt"))

    @property
    def views(self) -> int | None:
        """Return the view counter, or None when it is unknown."""
        return parse_counter(self.data.get("views"))

    @property
    def engagement_rate(self) -> Fraction | None:
        """Return (likes + comments + shares) / views when every counter is known and views > 0."""
        views = self.views
        parts = [parse_counter(self.data.get(name)) for name in ("likes", "comments", "shares")]
        if views is None or views <= 0 or None in parts:
            return None
        return Fraction(sum(part for part in parts if part is not None), views)

    def recency_key(self) -> tuple[datetime, int, str]:
        """Sort key: publish time, then numeric video ID order."""
        video_id = self.video_id or ""
        published = self.published_at or datetime.min.replace(tzinfo=UTC)
        return (published, len(video_id), video_id)


@dataclass(frozen=True)
class EngagementSummary:
    """Median engagement rate over videos with fully known counters."""

    median_er: Fraction | None
    sample_size: int
    sufficient: bool


@dataclass(frozen=True)
class WindowSelection:
    """Videos inside a time window and the counts of excluded videos."""

    videos: "VideoCollection"
    excluded_unknown_date: int
    excluded_outside_window: int


class VideoCollection:
    """Ordered collection of video records with window and engagement operations."""

    def __init__(self, videos: Iterable[Mapping[str, JsonValue] | VideoRecord]) -> None:
        """Wrap snapshots as records, keeping their order."""
        self.records = [v if isinstance(v, VideoRecord) else VideoRecord(v) for v in videos]

    def __len__(self) -> int:
        """Return the number of records."""
        return len(self.records)

    def __iter__(self) -> Iterator[VideoRecord]:
        """Iterate over records in order."""
        return iter(self.records)

    def snapshots(self) -> list[Mapping[str, JsonValue]]:
        """Return the wrapped snapshots in order."""
        return [record.data for record in self.records]

    def unique(self) -> "VideoCollection":
        """Keep the first record per video ID and drop records without an ID."""
        seen: set[str] = set()
        result = []
        for record in self.records:
            if record.video_id and record.video_id not in seen:
                seen.add(record.video_id)
                result.append(record)
        return VideoCollection(result)

    def within(self, now: datetime, days: int) -> WindowSelection:
        """Select the exact UTC window [now - days, now], newest first."""
        now = require_aware(now)
        start = now - timedelta(days=days)
        kept, unknown, outside = [], 0, 0
        for record in self.records:
            published = record.published_at
            if published is None:
                unknown += 1
            elif start <= published <= now:
                kept.append(record)
            else:
                outside += 1
        kept.sort(key=VideoRecord.recency_key, reverse=True)
        return WindowSelection(VideoCollection(kept), unknown, outside)

    def head(self, limit: int) -> "VideoCollection":
        """Return the first ``limit`` records."""
        return VideoCollection(self.records[:limit])

    def engagement(self, min_sample: int) -> EngagementSummary:
        """Return the median engagement rate; None below ``min_sample`` valid videos."""
        rates = [r.engagement_rate for r in self.records if r.engagement_rate is not None]
        sufficient = len(rates) >= min_sample
        return EngagementSummary(
            median_er=median_fraction(rates) if sufficient else None,
            sample_size=len(rates),
            sufficient=sufficient,
        )

    def median_views(self) -> str | None:
        """Return the exact median of known view counters."""
        return median_counter([r.views for r in self.records if r.views is not None])

    def engagement_dates(self) -> tuple[str | None, str | None]:
        """Return the earliest and latest publish times of videos with a known engagement rate."""
        dates = [
            r.published_at
            for r in self.records
            if r.engagement_rate is not None and r.published_at is not None
        ]
        if not dates:
            return None, None
        return format_timestamp(min(dates)), format_timestamp(max(dates))
