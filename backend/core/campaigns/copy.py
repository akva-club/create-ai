"""Semantic validation for original campaign strategy and per-post copy."""

import re

from backend.core.campaigns.contracts import CampaignCopy, CampaignResult, ContextBundle, PostBatch
from backend.core.campaigns.evidence import captions
from backend.core.campaigns.rules import CAMPAIGN_RULES
from backend.core.common.copy import NON_ENGLISH, SourceCaptions
from backend.core.common.text import normalize_text
from backend.core.errors import DomainError


def validate_copy(
    copy: PostBatch, context: ContextBundle, count: int, previous: CampaignResult | None = None
) -> None:
    """Reject missing posts, duplicate hooks, copied references and unsupported claims."""
    if len(copy.posts) != count:
        raise DomainError("LLM_UNAVAILABLE", "The model returned the wrong number of posts.")
    texts = []
    if isinstance(copy, CampaignCopy):
        if bool(context.creators) != (copy.invitation is not None):
            raise DomainError(
                "LLM_UNAVAILABLE", "The invitation does not match the recipient selection."
            )
        texts.append(copy.strategy)
        if copy.invitation:
            if re.match(r"\s*(?:hello|hi\b|dear\b)", copy.invitation, re.I):
                raise DomainError("LLM_UNAVAILABLE", "The model must omit the greeting.")
            texts.append(copy.invitation)
    source_captions = [
        caption for snapshot in context.snapshots for caption in captions(snapshot.data)
    ]
    source_captions += [str(video.get("caption") or "") for video in context.references]
    source_captions.extend(idea.hook for idea in context.ideas)
    source_captions.extend(context.research_captions)
    source_captions.extend(context.trend_examples)
    sources = SourceCaptions(source_captions)
    hooks = (
        {normalize_text(h) for s in previous.videoScripts for h in (s.hook, s.alternateHook)}
        if previous
        else set()
    )
    for post in copy.posts:
        ids = post.evidence_ids
        if len(set(ids)) != len(ids) or not set(ids).issubset(context.evidence_ids):
            raise DomainError(
                "LLM_UNAVAILABLE", "Model cited evidence outside the selected context."
            )
        for hook in [post.hook, post.alternateHook]:
            normalized = normalize_text(hook)
            if not normalized or normalized in hooks or sources.copied_by(hook):
                raise DomainError(
                    "LLM_UNAVAILABLE", "A hook repeats another opening or source caption."
                )
            hooks.add(normalized)
        texts.extend(
            [
                post.task,
                post.hook,
                post.alternateHook,
                *post.shots,
                post.caption,
                post.cta,
                post.hypothesis,
            ]
        )
    for text in texts:
        if not context.creators and re.search(
            r"\b(?:collab(?:s|orat\w*)?|sponsorship|influencer outreach)\b", text, re.I
        ):
            raise DomainError("LLM_UNAVAILABLE", "The model proposed a partner in a solo plan.")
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
