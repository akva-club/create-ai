"""Semantic validation of generated research ideas against the visible sample."""

from collections.abc import Iterable

from backend.core.common.copy import SourceCaptions
from backend.core.common.text import WORD_TOKEN, normalize_text, word_tokens
from backend.core.errors import DomainError
from backend.core.research.contracts import ResearchCopy, ResearchIdeaCopy
from backend.core.research.sampling import RESEARCH_RULES, ResearchSample


class IdeaValidator:
    """Drop ideas with unknown evidence, claims, copied hooks or borrowed names."""

    IGNORED_NAMES = frozenset({"pov", "tiktok", "fyp", "foryou", "foryoupage", "viral", "trend"})
    SENTENCE_END = ".!?…:\n"

    def __init__(self, sample: ResearchSample, allowed_texts: Iterable[str]) -> None:
        """Bind the aliases and captions the model saw and the names the brief confirms."""
        self.visible = {str(video["evidenceAlias"]): video for video in sample.visible}
        captions = [str(video.get("caption") or "") for video in self.visible.values()]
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
        if set().union(*(word_tokens(text) for text in texts)) & self.foreign:
            issues.append("FOREIGN_ENTITY")
        return issues

    @classmethod
    def foreign_names(cls, captions: Iterable[str], allowed_texts: Iterable[str]) -> set[str]:
        """Return hashtags and mid-sentence capitalized words not confirmed by the brief."""
        allowed = set().union(*(word_tokens(text) for text in allowed_texts))
        names = set()
        for caption in captions:
            for match in WORD_TOKEN.finditer(caption):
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
