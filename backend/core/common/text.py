"""Text normalization and whole-word keyword matching shared by scoring domains."""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from fractions import Fraction

WORD_TOKEN = re.compile(r"[#]?\w[\w'’-]*")


def normalize_text(value: str) -> str:
    """Return NFKC-normalized, casefolded text with collapsed whitespace."""
    folded = unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", value).casefold())
    return " ".join(folded.split())


def word_tokens(text: str) -> set[str]:
    """Return normalized word tokens without leading ``#``."""
    return {token.lstrip("#") for token in WORD_TOKEN.findall(normalize_text(text))}


@dataclass(frozen=True)
class KeywordCoverage:
    """Matched keywords and their exact share of all keywords."""

    keywords: list[str]
    matched: list[str]
    coverage: Fraction


class Keywords:
    """Normalized, deduplicated keywords matched as whole words or phrases."""

    def __init__(self, keywords: Iterable[str]) -> None:
        """Normalize keywords, drop blanks and duplicates, and compile boundary patterns."""
        values: list[str] = []
        for keyword in keywords:
            normalized = normalize_text(keyword)
            if normalized and normalized not in values:
                values.append(normalized)
        self.values = values
        self._patterns = [re.compile(rf"(?<!\w){re.escape(k)}(?!\w)") for k in values]

    def matched(self, texts: Iterable[str]) -> list[str]:
        """Return keywords, in keyword order, found in any of the texts."""
        normalized = [normalize_text(text) for text in texts if text]
        return [
            keyword
            for keyword, pattern in zip(self.values, self._patterns, strict=True)
            if any(pattern.search(text) for text in normalized)
        ]

    def coverage(self, texts: Iterable[str]) -> KeywordCoverage:
        """Return matched keywords and their share; zero when there are no keywords."""
        matched = self.matched(texts)
        share = Fraction(len(matched), len(self.values)) if self.values else Fraction(0)
        return KeywordCoverage(keywords=list(self.values), matched=matched, coverage=share)
