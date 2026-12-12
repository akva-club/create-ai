"""Semantic validation of generated research ideas against the visible sample."""

import re
from collections.abc import Iterable

from backend.core.common.copy import PLACEHOLDER, UNSUPPORTED_CLAIM, is_english
from backend.core.common.text import normalize_text
from backend.core.errors import DomainError
from backend.core.research.contracts import ResearchCopy, ResearchIdeaCopy
from backend.core.research.sampling import ResearchSample


class IdeaValidator:
    """Drop ideas with unknown evidence, claims, copied hooks or borrowed names."""

    TOKEN = re.compile(r"[#]?\w[\w'’-]*")
    IGNORED_NAMES = frozenset({"pov", "tiktok", "fyp", "foryou", "foryoupage", "viral", "trend"})
    SENTENCE_END = ".!?…:\n"

    def __init__(self, sample: ResearchSample, allowed_texts: Iterable[str]) -> None:
        """Bind the aliases and captions the model saw and the names the brief confirms."""
        self.visible = {str(video["evidenceAlias"]): video for video in sample.visible}
        self.captions = [str(video.get("caption") or "") for video in self.visible.values()]
        self.foreign = self.foreign_names(self.captions, allowed_texts)

    def validate(self, copy: ResearchCopy) -> list[ResearchIdeaCopy]:
        """Return the valid ideas; raise LLM_UNAVAILABLE when none remain."""
        valid = [idea for idea in copy.ideas if not self.issues(idea)]
        if not valid:
            raise DomainError("LLM_UNAVAILABLE", "No generated research idea passed validation.")
        return valid

    def issues(self, idea: ResearchIdeaCopy) -> list[str]:
        """Return the rule violations of one idea, in a stable order."""
        issues: list[str] = []
        if not set(idea.video_ids) <= self.visible.keys():
            issues.append("UNKNOWN_EVIDENCE")
        texts = [idea.title, idea.proposal, idea.hook]
        if not all(is_english(text) for text in texts):
            issues.append("NON_ENGLISH")
        if any(UNSUPPORTED_CLAIM.search(text) for text in texts):
            issues.append("UNSUPPORTED_CLAIM")
        if any(PLACEHOLDER.search(text) for text in texts):
            issues.append("PLACEHOLDER")
        if self.copies_caption(idea.hook, self.captions):
            issues.append("COPIED_HOOK")
        if set().union(*(self.tokens(text) for text in texts)) & self.foreign:
            issues.append("FOREIGN_ENTITY")
        return issues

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

    @classmethod
    def foreign_names(cls, captions: Iterable[str], allowed_texts: Iterable[str]) -> set[str]:
        """Return hashtags and mid-sentence capitalized words not confirmed by the brief."""
        allowed = set().union(*(cls.tokens(text) for text in allowed_texts))
        names = set()
        for caption in captions:
            for match in cls.TOKEN.finditer(caption):
                token = match.group()
                word = token.lstrip("#")
                before = caption[: match.start()].rstrip()
                sentence_start = not before or before[-1] in cls.SENTENCE_END
                is_name = token.startswith("#") or (word[:1].isupper() and not sentence_start)
                if len(word) < 3 or not is_name:
                    continue
                normalized = normalize_text(word)
                if normalized not in allowed and normalized not in cls.IGNORED_NAMES:
                    names.add(normalized)
        return names
