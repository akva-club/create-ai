"""Semantic validation of generated research ideas against the visible sample."""

import re
from collections.abc import Iterable

from backend.core.common.copy import SourceCaptions
from backend.core.common.text import WORD_TOKEN, normalize_text, word_tokens
from backend.core.errors import DomainError
from backend.core.research.contracts import ResearchCopy, ResearchIdeaCopy
from backend.core.research.rules import RESEARCH_RULES
from backend.core.research.sampling import ResearchSample


class IdeaValidator:
    """Drop ideas with unknown evidence, claims, copied hooks or borrowed names."""

    IGNORED_NAMES = frozenset({"pov", "tiktok", "fyp", "foryou", "foryoupage", "viral", "trend"})
    APOSTROPHE = re.compile(r"['’]")

    def __init__(
        self, sample: ResearchSample, allowed_texts: Iterable[str], examples: Iterable[str] = ()
    ) -> None:
        """Bind the aliases and captions the model saw and the names the brief confirms."""
        self.visible = {str(video["evidenceAlias"]): video for video in sample.visible}
        captions = [str(video.get("caption") or "") for video in self.visible.values()]
        captions.extend(examples)
        self.sources = SourceCaptions(captions)
        self.foreign = self.foreign_names(captions, allowed_texts)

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
        issues += RESEARCH_RULES.violations(texts)
        if self.sources.copied_by(idea.hook):
            issues.append("COPIED_HOOK")
        if set().union(*(self.scan(text)[0] for text in texts)) & self.foreign:
            issues.append("FOREIGN_ENTITY")
        return issues

    @classmethod
    def foreign_names(cls, captions: Iterable[str], allowed_texts: Iterable[str]) -> set[str]:
        """Return names the captions use and never write in lowercase, minus the brief's."""
        allowed = set().union(*(word_tokens(text) for text in allowed_texts))
        names: set[str] = set()
        common: set[str] = set()
        for caption in captions:
            caption_names, caption_common = cls.scan(caption)
            names |= caption_names
            common |= caption_common
        return names - common - allowed - cls.IGNORED_NAMES

    @classmethod
    def scan(cls, text: str) -> tuple[set[str], set[str]]:
        """Return the name-like and the lowercase words of a text, normalized.

        A word is name-like when it is a capitalized hashtag or is capitalized right
        after another word or a comma; text after an apostrophe is dropped.
        """
        names: set[str] = set()
        common: set[str] = set()
        for match in WORD_TOKEN.finditer(text):
            token = match.group()
            word = cls.APOSTROPHE.split(token.lstrip("#"))[0]
            if word.islower():
                common.add(normalize_text(word))
                continue
            before = text[: match.start()].rstrip(" ")
            mid_sentence = bool(before) and (before[-1].isalnum() or before[-1] == ",")
            if len(word) >= 3 and word[:1].isupper() and (token.startswith("#") or mid_sentence):
                names.add(normalize_text(word))
        return names, common
