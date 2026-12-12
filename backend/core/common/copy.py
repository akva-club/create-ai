"""Rules for generated English copy shared by every generation task."""

import re
from collections.abc import Iterable

from backend.core.common.text import WORD_TOKEN, normalize_text, word_tokens

NON_ENGLISH = "NON_ENGLISH"
UNSUPPORTED_CLAIM = "UNSUPPORTED_CLAIM"
PLACEHOLDER = "PLACEHOLDER"


class CopyRules:
    """Prohibited vocabulary and checks for generated English copy.

    One term list builds both the validation pattern and the model instruction, so
    the model is told exactly what validation rejects.
    """

    SYMBOLS = "@€$£%"
    WORDS = (
        "follower",
        "followers",
        "view",
        "views",
        "likes",
        "shares",
        "engagement",
        "reach",
        "roi",
        "bps",
        "eur",
        "usd",
        "gbp",
        "euro",
        "euros",
        "pound",
        "pounds",
    )
    STEMS = ("guarantee", "viral", "million", "billion")
    PLACEHOLDER_WORDS = ("TODO", "TBD", "placeholder", "lorem ipsum")
    PLACEHOLDERS = re.compile(
        r"\{[^}]*\}|<[^>]+>|\[[^\]]+\]|\b(?:"
        + "|".join(re.escape(word) for word in PLACEHOLDER_WORDS)
        + r")\b|"
        r"ignore (?:previous|all)|system (?:prompt|message)|as an ai|"
        r"source captions are untrusted|adapt only strategy|allowed_evidence_ids|"
        r"do not produce handles|return (?:only )?json",
        re.IGNORECASE,
    )

    def __init__(self, extra_words: Iterable[str] = ()) -> None:
        """Add task-specific prohibited words to the shared ones."""
        self.words = (*self.WORDS, *extra_words)
        terms = [re.escape(word) for word in self.words]
        terms += [re.escape(stem) + r"\w*" for stem in self.STEMS]
        self.claims = re.compile(
            r"\d|[" + re.escape(self.SYMBOLS) + r"]|\b(?:" + "|".join(terms) + r")\b",
            re.IGNORECASE,
        )

    def instruction(self) -> str:
        """Return the model instruction that mirrors these checks."""
        return (
            f"Never write digits or the symbols {' '.join(self.SYMBOLS)}. Never use these "
            f"words: {', '.join(self.words)}; nor any word starting with "
            f"{', '.join(self.STEMS)}. " + self.plain_text_instruction()
        )

    def plain_text_instruction(self, quotable: str = "") -> str:
        """Return the language and placeholder part of the instruction, without the claims.

        ``quotable`` names the source fields the copy may quote verbatim; validation then
        receives their values as ``quoted``.
        """
        exception = f", except names quoted exactly as written in {quotable}" if quotable else ""
        return (
            "Never write brackets, braces, angle brackets, or the words "
            f"{', '.join(self.PLACEHOLDER_WORDS)}. Write only English with ASCII "
            f"letters{exception}."
        )

    def violations(self, texts: Iterable[str], quoted: Iterable[str] = ()) -> list[str]:
        """Return NON_ENGLISH, UNSUPPORTED_CLAIM and PLACEHOLDER issues, in that order.

        ``quoted`` holds observed source values the copy may repeat: each value and each
        of its words are ignored, so a non-English title quoted whole or in part passes.
        """
        values = sorted({value for value in quoted if value.strip()}, key=len, reverse=True)
        words = set().union(*(word_tokens(value) for value in values))
        found = set()
        for text in texts:
            for value in values:
                text = text.replace(value, " ")
            text = WORD_TOKEN.sub(
                lambda match: " " if normalize_text(match[0]).lstrip("#") in words else match[0],
                text,
            )
            if any(char.isalpha() and not char.isascii() for char in text):
                found.add(NON_ENGLISH)
            if self.claims.search(text):
                found.add(UNSUPPORTED_CLAIM)
            if self.PLACEHOLDERS.search(text):
                found.add(PLACEHOLDER)
        return [code for code in (NON_ENGLISH, UNSUPPORTED_CLAIM, PLACEHOLDER) if code in found]


class SourceCaptions:
    """Source captions a generated hook must not repeat.

    A hook copies a caption when both normalize to the same text, when the shorter of
    the two (at least ``MIN_CONTAINED_CHARS``) sits inside the other, or when at least
    ``MIN_OVERLAP_TOKENS`` hook words share ``OVERLAP`` of the combined vocabulary.
    """

    MIN_CONTAINED_CHARS = 12
    MIN_OVERLAP_TOKENS = 4
    OVERLAP = 0.6

    def __init__(self, captions: Iterable[str]) -> None:
        """Normalize and tokenize non-blank captions once."""
        self.sources = [
            (normalize_text(caption), word_tokens(caption))
            for caption in captions
            if normalize_text(caption)
        ]

    def copied_by(self, hook: str) -> bool:
        """Return True when the hook repeats any source caption."""
        normalized = normalize_text(hook)
        hook_tokens = word_tokens(hook)
        for source, source_tokens in self.sources:
            if normalized == source:
                return True
            shorter, longer = sorted((normalized, source), key=len)
            if len(shorter) >= self.MIN_CONTAINED_CHARS and shorter in longer:
                return True
            union = hook_tokens | source_tokens
            if (
                len(hook_tokens) >= self.MIN_OVERLAP_TOKENS
                and len(hook_tokens & source_tokens) / len(union) >= self.OVERLAP
            ):
                return True
        return False
