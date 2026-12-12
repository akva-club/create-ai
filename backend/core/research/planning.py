"""Validated research requests and query suggestions; no provider calls."""

from collections.abc import Sequence
from dataclasses import dataclass

from backend.core.common.text import Keywords, normalize_text
from backend.core.common.types import JsonObject
from backend.core.common.validation import invalid
from backend.core.integrations.scrapecreators.requests import OperationCosts, ProviderRequest
from backend.core.research.sampling import MAX_SAMPLE

MAX_QUERIES = 3


@dataclass(frozen=True)
class ResearchRequest:
    """One to three unique queries over a 7- or 30-day window."""

    queries: list[str]
    days: int

    @classmethod
    def validated(cls, queries: object, days: object) -> "ResearchRequest":
        """Validate transport input; raise VALIDATION_ERROR on any violation."""
        if isinstance(days, bool) or not isinstance(days, int):
            invalid("days must be 7 or 30.")
        if days not in ProviderRequest.RESEARCH_DATE_POSTED:
            invalid("days must be 7 or 30.")
        return cls(queries=cls.clean_queries(queries), days=days)

    @staticmethod
    def clean_queries(queries: object) -> list[str]:
        """Return 1-3 unique, trimmed queries of at most 180 characters."""
        if not isinstance(queries, list):
            invalid("Queries must be a list.")
        result, seen = [], set()
        for query in queries:
            clean = ProviderRequest.clean_query(query, ProviderRequest.RESEARCH_QUERY_MAX)
            key = normalize_text(clean)
            if key in seen:
                invalid("Queries must be unique.")
            seen.add(key)
            result.append(clean)
        if not 1 <= len(result) <= MAX_QUERIES:
            invalid("Provide 1-3 queries.")
        return result

    @property
    def source_time_filter(self) -> str:
        """Return the vendor ``date_posted`` value of the window."""
        return ProviderRequest.RESEARCH_DATE_POSTED[self.days]


class QueryPlanner:
    """Suggest seed, seed + genre and seed + POV queries and estimate their cost."""

    def suggest(self, seed: str, keywords: Sequence[str], genre: str) -> list[str]:
        """Return up to three unique queries; an empty seed uses the first three keywords."""
        base = self._clip(seed) or self._clip(" ".join(k.strip() for k in list(keywords)[:3]))
        if not base:
            return []
        candidates = [base]
        if normalize_text(genre) and not Keywords([genre]).matched([base]):
            candidates.append(self._clip(f"{base} {genre.strip()}"))
        candidates.append(self._clip(f"{base} POV"))
        unique: dict[str, str] = {}
        for candidate in candidates:
            unique.setdefault(normalize_text(candidate), candidate)
        return list(unique.values())[:MAX_QUERIES]

    @staticmethod
    def plan(queries: list[str], available_to_spend: int) -> JsonObject:
        """Return the research plan with its upper credit estimate."""
        return {
            "queries": list(queries),
            "maxQueries": MAX_QUERIES,
            "estimatedCredits": len(queries) * OperationCosts.RESEARCH_PER_QUERY,
            "maxVideos": MAX_SAMPLE,
            "availableToSpend": available_to_spend,
        }

    @staticmethod
    def _clip(text: str, limit: int = ProviderRequest.RESEARCH_QUERY_MAX) -> str:
        """Collapse whitespace and cut at a word boundary within ``limit`` characters."""
        text = " ".join(text.split())
        if len(text) <= limit:
            return text
        return text[:limit].rsplit(" ", 1)[0] or text[:limit]
