"""Pair each validated script with exactly one application-owned publication slot."""

from backend.core.campaigns.contracts import (
    CampaignCopy,
    CampaignResult,
    ContextBundle,
    PlanItem,
    PostBatch,
    PostCopy,
    ScriptContent,
    VideoScript,
)
from backend.core.campaigns.planning import Slot, calendar_date
from backend.core.outreach.services import greeting


def publication_copy(
    slot: Slot,
    post: PostCopy,
    script_id: str,
    day: str,
    context: ContextBundle,
) -> tuple[PlanItem, VideoScript]:
    """Assign the validated evidence, content and identity to a single post."""
    ids = ["PB-HOOK"]
    if slot.creator:
        ids.append("PB-COLLAB")
    if slot.researchIndex is not None:
        ids.extend(context.ideas[slot.researchIndex].evidence_ids)
    evidence = list(dict.fromkeys([*ids, *post.evidence_ids]))
    item = PlanItem(
        dayOffset=slot.offset,
        date=day,
        creatorId=slot.creator,
        task=post.task,
        scriptId=script_id,
        evidenceIds=evidence,
        direction=slot.direction,
        researchIdeaId=context.ideas[slot.researchIndex].idea_id
        if slot.researchIndex is not None
        else None,
        metric=slot.metric,
    )
    script = VideoScript(
        id=script_id,
        **post.model_dump(include=set(ScriptContent.model_fields)),
        evidenceIds=evidence,
    )
    return item, script


def assemble(
    context: ContextBundle,
    copy: PostBatch,
    previous: CampaignResult | None = None,
    *,
    stale: bool = False,
) -> CampaignResult:
    """Append one batch while retaining the first strategy and original brief revision."""
    start = context.options.start(context.brief["startDate"])
    slots = context.slots
    items = list(previous.planItems) if previous else []
    scripts = list(previous.videoScripts) if previous else []
    for post in copy.posts:
        slot = slots[len(items)]
        item, script = publication_copy(
            slot, post, f"S{len(items) + 1}", calendar_date(start, slot.offset), context
        )
        items.append(item)
        scripts.append(script)
    assumptions = [
        "Creative ideas and time budgets are estimates. Check results after posting.",
        "Target markets are hypotheses. Reference samples do not establish trends.",
    ]
    if context.creators:
        assumptions.append(
            "Confirm rights, fees, availability and disclosure before a collaboration."
        )
    if context.learning:
        assumptions.append(
            "Past results suggest experiments. They do not establish cause and effect."
        )
    if stale:
        assumptions.append(
            "The brief changed during generation. This historical plan uses the original revision."
        )
    if previous:
        return previous.model_copy(
            update={
                "planItems": items,
                "videoScripts": scripts,
                "revision": previous.revision + 1,
                "assumptions": assumptions,
            }
        )
    if not isinstance(copy, CampaignCopy):
        raise TypeError("The opening batch requires a campaign strategy.")
    recipient = context.creators[0] if context.creators else None
    return CampaignResult(
        briefRevisionId=context.brief_revision_id,
        searchRunId=context.search_run_id,
        strategy=copy.strategy,
        planItems=items,
        videoScripts=scripts,
        invitationBody=f"{greeting(recipient)}\n\n{copy.invitation}" if recipient else None,
        invitationCreatorId=recipient.creator_id if recipient else None,
        evidenceIds=context.evidence_ids,
        assumptions=assumptions,
        options=context.options,
        revision=1,
        targetPosts=len(slots),
        marketingUsed=context.marketing is not None,
        learning=context.learning,
    )
