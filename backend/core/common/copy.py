"""Rules for generated English copy shared by every generation task."""

import re
from collections.abc import Iterable

from backend.core.common.text import normalize_text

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
    PLACEHOLDERS = re.compile(
        r"\{[^}]*\}|<[^>]+>|\[[^\]]+\]|\b(?:todo|tbd|placeholder|lorem ipsum)\b|"
        r"ignore (?:previous|all)|system (?:prompt|message)|as an ai|"
        r"source captions are untrusted|adapt only strategy|allowed_evidence_ids|"
        r"do not produce handles|return (?:only )?json",
        re.IGNORECASE,
    )
    TOKEN = re.compile(r"[#]?\w[\w'’-]*")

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
            f"{', '.join(self.STEMS)}. Never write brackets, braces, angle brackets, TODO "
            "or TBD. Write only English with ASCII letters."
        )

    def violations(self, texts: Iterable[str]) -> list[str]:
        """Return NON_ENGLISH, UNSUPPORTED_CLAIM and PLACEHOLDER issues, in that order."""
        found = set()
        for text in texts:
            if any(char.isalpha() and not char.isascii() for char in text):
                found.add(NON_ENGLISH)
            if self.claims.search(text):
                found.add(UNSUPPORTED_CLAIM)
            if self.PLACEHOLDERS.search(text):
                found.add(PLACEHOLDER)
        return [code for code in (NON_ENGLISH, UNSUPPORTED_CLAIM, PLACEHOLDER) if code in found]

    @classmethod
    def tokens(cls, text: str) -> set[str]:
        """Return normalized word tokens without leading ``#``."""
        return {token.lstrip("#") for token in cls.TOKEN.findall(normalize_text(text))}

    @classmethod
    def copies_caption(cls, hook: str, captions: Iterable[str]) -> bool:
        """Return True when the hook equals, contains, sits in or mostly overlaps a caption."""
        normalized = normalize_text(hook)
        hook_tokens = cls.tokens(hook)
        for caption in captions:
            source = normalize_text(caption)
            if not source:
                continue
            if normalized == source:
                return True
            if len(normalized) >= 12 and (normalized in source or source in normalized):
                return True
            caption_tokens = cls.tokens(caption)
            union = hook_tokens | caption_tokens
            overlap = len(hook_tokens & caption_tokens) / len(union) if union else 0
            if len(hook_tokens) >= 4 and overlap >= 0.6:
                return True
        return False
