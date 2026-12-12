"""Semantic validation of generated English campaign copy."""

import re

from backend.core.campaigns.contracts import CampaignCopy, ContextBundle
from backend.core.campaigns.evidence import captions
from backend.core.campaigns.rules import CAMPAIGN_RULES
from backend.core.common.copy import NON_ENGLISH, SourceCaptions
from backend.core.errors import DomainError


def validate_copy(copy: CampaignCopy, context: ContextBundle) -> CampaignCopy:
    """Reject non-English text, unsupported claims, invalid citations, and copied hooks."""
    if len(set(copy.evidence_ids)) != len(copy.evidence_ids) or not set(copy.evidence_ids).issubset(
        context.evidence_ids
    ):
        raise DomainError("LLM_UNAVAILABLE", "Model cited evidence outside the selected context.")
    if bool(context.creators) != (copy.invitation is not None):
        raise DomainError(
            "LLM_UNAVAILABLE", "The invitation does not match the recipient selection."
        )
    texts = [copy.strategy, *copy.hooks, *copy.captions]
    if copy.invitation is not None:
        texts.append(copy.invitation)
    for text in texts:
        violations = CAMPAIGN_RULES.violations([text])
        if NON_ENGLISH in violations:
            raise DomainError("LLM_UNAVAILABLE", "Generated copy must be English.")
        if violations:
            raise DomainError(
                "LLM_UNAVAILABLE", "Model copy contains a prohibited claim or placeholder."
            )
        if any(
            re.search(r"(?<!\w)" + re.escape(creator.handle) + r"(?!\w)", text, re.I)
            for creator in context.creators
        ):
            raise DomainError("LLM_UNAVAILABLE", "Creator handles must be inserted by code.")
    if copy.invitation and re.match(r"\s*(?:hello|hi\b|dear\b)", copy.invitation, re.I):
        raise DomainError("LLM_UNAVAILABLE", "The model must omit the greeting.")
    source_captions = [
        caption for snapshot in context.snapshots for caption in captions(snapshot.data)
    ]
    source_captions += [str(video.get("caption") or "") for video in context.references]
    sources = SourceCaptions(source_captions)
    for hook in copy.hooks:
        if sources.copied_by(hook):
            raise DomainError("LLM_UNAVAILABLE", "A model hook repeats a source caption.")
    return copy
