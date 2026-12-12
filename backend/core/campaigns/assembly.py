"""Deterministic campaign structure built exclusively from validated inputs."""

from datetime import date, timedelta
from typing import Literal, cast

from backend.core.campaigns.contracts import (
    CampaignCopy,
    CampaignResult,
    ContextBundle,
    PlanItem,
    VideoScript,
)
from backend.core.outreach.services import greeting

CALENDAR = (
    ("Agree on rights, the track excerpt, and the campaign objective.", None, "PB-COLLAB"),
    ("Choose the posting formats, channels, and production resources.", None, "PB-COLLAB"),
    ("Prepare the release assets and confirm the production responsibilities.", None, "PB-COLLAB"),
    ("Prepare and discuss the first script.", "S1", "PB-HOOK"),
    ("Prepare a second creative direction.", "S2", "PB-HOOK"),
    ("Agree on copy, collaboration disclosure, and publication timing.", None, "PB-COLLAB"),
    ("Record observations and formulate the next hypothesis.", None, "PB-LEARN"),
)
STORYBOARDS = (
    [
        "0-3s: Show a personal object or moment.",
        "3-10s: Transition with the track.",
        "10-18s: Finish with a question.",
    ],
    [
        "0-3s: Show an everyday scene.",
        "3-12s: Change the mood with music.",
        "12-20s: React and invite an original interpretation.",
    ],
)


def assemble(context: ContextBundle, copy: CampaignCopy, *, stale: bool = False) -> CampaignResult:
    """Build a seven-day plan and two scripts; preserve the input brief revision."""
    start = date.fromisoformat(context.brief["startDate"])
    recipient = context.creators[0] if context.creators else None
    plan = [
        PlanItem(
            dayOffset=day,
            date=(start + timedelta(days=day)).isoformat(),
            creatorId=context.creators[day % len(context.creators)].creator_id
            if context.creators
            else None,
            task=task,
            scriptId=script,
            evidenceIds=[playbook],
        )
        for day, (task, script, playbook) in enumerate(CALENDAR)
    ]
    scripts = [
        VideoScript(
            id=cast(Literal["S1", "S2"], f"S{index + 1}"),
            hook=copy.hooks[index],
            shots=shots,
            caption=copy.captions[index],
            evidenceIds=list(dict.fromkeys(["PB-HOOK", *copy.evidence_ids])),
        )
        for index, shots in enumerate(STORYBOARDS)
    ]
    assumptions = [
        "Playbooks are team recommendations, not measured market facts.",
        "Target countries do not establish audience geography or demographics.",
        "Rates, rights, and publication timing require agreement; results are not guaranteed.",
        "Creator assignments are limited to shortlisted matches from the selected search."
        if context.search_run_id
        else "This plan uses the brief alone. Creator assignments remain open.",
    ]
    if stale:
        assumptions.append(
            "The brief changed during generation; this is a historical plan for the input revision."
        )
    return CampaignResult(
        briefRevisionId=context.brief_revision_id,
        searchRunId=context.search_run_id,
        strategy=copy.strategy,
        planItems=plan,
        videoScripts=scripts,
        invitationBody=f"{greeting(recipient)}\n\n{copy.invitation}" if recipient else None,
        invitationCreatorId=recipient.creator_id if recipient else None,
        evidenceIds=list(dict.fromkeys([*context.evidence_ids, *copy.evidence_ids])),
        assumptions=assumptions,
        generationMode="OLLAMA",
        generationError="",
    )
