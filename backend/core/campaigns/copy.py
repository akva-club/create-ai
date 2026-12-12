"""Semantic validation of generated English campaign copy."""

import re

from backend.core.campaigns.contracts import CampaignCopy, ContextBundle
from backend.core.campaigns.evidence import captions
from backend.core.common.copy import (
    PLACEHOLDER,
    UNSUPPORTED_CLAIM,
    is_english,
    normalized_words,
)
from backend.core.errors import DomainError

AUDIENCE_CLAIM = re.compile(r"\b(?:free|diaspora|demographic|audience)\b", re.IGNORECASE)


def validate_copy(copy: CampaignCopy, context: ContextBundle) -> CampaignCopy:
    """Reject non-English text, unsupported claims, invalid citations, and copied hooks."""
    if len(set(copy.evidence_ids)) != len(copy.evidence_ids) or not set(copy.evidence_ids).issubset(
        context.evidence_ids
    ):
        raise DomainError("LLM_UNAVAILABLE", "Model cited evidence outside the selected context.")
    texts = [copy.strategy, *copy.hooks, *copy.captions, copy.invitation]
    for text in texts:
        if not is_english(text):
            raise DomainError("LLM_UNAVAILABLE", "Generated copy must be English.")
        if any(rule.search(text) for rule in (UNSUPPORTED_CLAIM, AUDIENCE_CLAIM, PLACEHOLDER)):
            raise DomainError(
                "LLM_UNAVAILABLE", "Model copy contains a prohibited claim or placeholder."
            )
        if any(
            re.search(r"(?<!\w)" + re.escape(creator.handle) + r"(?!\w)", text, re.I)
            for creator in context.creators
        ):
            raise DomainError("LLM_UNAVAILABLE", "Creator handles must be inserted by code.")
    if re.match(r"\s*(?:hello|hi\b|dear\b)", copy.invitation, re.I):
        raise DomainError("LLM_UNAVAILABLE", "The model must omit the greeting.")
    source_captions = [
        caption for snapshot in context.snapshots for caption in captions(snapshot.data)
    ]
    source_captions += [video.get("caption", "") for video in context.references]
    for hook in copy.hooks:
        normalized = normalized_words(hook)
        if any(
            normalized and normalized in normalized_words(caption) for caption in source_captions
        ):
            raise DomainError("LLM_UNAVAILABLE", "A model hook repeats a source caption.")
    return copy
