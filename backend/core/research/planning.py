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
    def credit_bound(self) -> int:
        """Return the most credits the request can spend: one per query."""
        return len(self.queries) * OperationCosts.RESEARCH_PER_QUERY


@dataclass(frozen=True)
class ResearchPlan:
    """Queries of a research run and their upper credit estimate."""

    queries: list[str]
    estimated_credits: int
    available_to_spend: int
    max_queries: int = MAX_QUERIES
    max_videos: int = MAX_SAMPLE

    def payload(self) -> JsonObject:
        """Return the public ``IdeaResearchPlan`` fields."""
        return {
            "queries": list(self.queries),
            "maxQueries": self.max_queries,
            "estimatedCredits": self.estimated_credits,
            "maxVideos": self.max_videos,
            "availableToSpend": self.available_to_spend,
        }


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
    def plan(request: ResearchRequest, available_to_spend: int) -> ResearchPlan:
        """Return the plan of a validated request with its upper credit estimate."""
        return ResearchPlan(
            queries=list(request.queries),
            estimated_credits=request.credit_bound,
            available_to_spend=available_to_spend,
        )

    @staticmethod
    def _clip(text: str, limit: int = ProviderRequest.RESEARCH_QUERY_MAX) -> str:
        """Collapse whitespace and cut at a word boundary within ``limit`` characters."""
        text = " ".join(text.split())
        if len(text) <= limit:
            return text
        return text[:limit].rsplit(" ", 1)[0] or text[:limit]
