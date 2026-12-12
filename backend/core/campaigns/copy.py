"""Semantic validation of generated English campaign copy."""

import re

from backend.core.campaigns.contracts import CampaignCopy, ContextBundle
from backend.core.campaigns.evidence import captions
from backend.core.errors import DomainError

FORBIDDEN = re.compile(
    r"\d|[@€$£%]|\b(?:eur|usd|gbp|roi|bps|followers?|views?|likes|shares|"
    r"engagement|reach|guarantee\w*|viral\w*|million\w*|billion\w*|"
    r"euros?|pounds?|free|diaspora|demographic|audience)\b",
    re.IGNORECASE,
)
PLACEHOLDER = re.compile(
    r"\{[^}]*\}|<[^>]+>|\[[^\]]+\]|\b(?:todo|tbd|placeholder|lorem ipsum)\b|"
    r"ignore (?:previous|all)|system (?:prompt|message)|as an ai|"
    r"source captions are untrusted|adapt only strategy|allowed_evidence_ids|"
    r"do not produce handles|return (?:only )?json",
    re.IGNORECASE,
)


def _normalized(text: str) -> str:
    """Normalize words for source-copy detection without modifying stored content."""
    return " ".join(re.findall(r"\w+", text.casefold()))


def validate_copy(copy: CampaignCopy, context: ContextBundle) -> CampaignCopy:
    """Reject non-English text, unsupported claims, invalid citations, and copied hooks."""
    if len(set(copy.evidence_ids)) != len(copy.evidence_ids) or not set(copy.evidence_ids).issubset(
        context.evidence_ids
    ):
        raise DomainError("LLM_UNAVAILABLE", "Model cited evidence outside the selected context.")
    texts = [copy.strategy, *copy.hooks, *copy.captions, copy.invitation]
    for text in texts:
        if any(c.isalpha() and not c.isascii() for c in text):
            raise DomainError("LLM_UNAVAILABLE", "Generated copy must be English.")
        if FORBIDDEN.search(text) or PLACEHOLDER.search(text):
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
        normalized = _normalized(hook)
        if any(normalized and normalized in _normalized(caption) for caption in source_captions):
            raise DomainError("LLM_UNAVAILABLE", "A model hook repeats a source caption.")
    return copy
