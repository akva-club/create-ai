"""Validated research requests and query suggestions; no provider calls."""

from collections.abc import Sequence
from dataclasses import dataclass

from backend.core.common.text import Keywords, normalize_text
from backend.core.common.validation import invalid
from backend.core.integrations.scrapecreators.requests import OperationCosts, ProviderRequest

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


def suggest_queries(keywords: Sequence[str], genre: str) -> list[str]:
    """Suggest distinct keyword, genre and POV queries within the provider limits."""
    base = _clip(" ".join(keywords[:3]))
    if not base:
        return []
    candidates = [base]
    if normalize_text(genre) and not Keywords([genre]).matched([base]):
        candidates.append(_clip(f"{base} {genre}"))
    candidates.append(_clip(f"{base} POV"))
    unique: dict[str, str] = {}
    for candidate in candidates:
        unique.setdefault(normalize_text(candidate), candidate)
    return list(unique.values())[:MAX_QUERIES]


def _clip(text: str) -> str:
    """Collapse whitespace and cut long suggestions at the last available word boundary."""
    text = " ".join(text.split())
    limit = ProviderRequest.RESEARCH_QUERY_MAX
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0]
