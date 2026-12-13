from django.db import transaction

from backend.core.api.serialization import presentation, project_shape, stamp
from backend.core.api.shapes import SOURCE_SHAPES
from backend.core.briefs.serialization import brief_payload
from backend.core.campaigns.serialization import campaign_payload
from backend.core.common.types import Actor, Identifier, JsonObject
from backend.core.creators.budget import (
    allocation,
    budget_for,
    budget_version,
    latest_budget,
    package_cost,
)
from backend.core.creators.serialization import audiences, search_payload, snapshot_provenance
from backend.core.outreach.serialization import draft_payload
from backend.core.projects.models import Project
from backend.core.projects.services import owned
from backend.core.research.serialization import research_payload
from backend.core.videos.serialization import job_payload, render_payload, template_payload


def history_payload(project: Project) -> JsonObject:
    """Assemble persisted revisions and runs without calling external services."""
    return {
        "briefs": [brief_payload(b) for b in project.briefs.all()],
        "searches": [search_payload(r) for r in project.searches.select_related("brief")],
        "campaigns": [campaign_payload(r) for r in project.campaigns.all()],
        "drafts": [draft_payload(r) for r in project.drafts.all()],
        "audiences": audiences(project),
        "ideaResearchRuns": [
            research_payload(r) for r in project.idea_research_runs.select_related("brief")
        ],
        "videoTemplates": [template_payload(t) for t in project.video_templates.all()],
        "videoRenders": [render_payload(r) for r in project.video_renders.select_related("upload")],
        "videoJobs": [job_payload(j) for j in project.video_jobs.select_related("upload")],
    }


def project_payload(project: Project) -> JsonObject:
    """Assemble the public project record, history, shortlist, and current budget."""
    history = history_payload(project)
    items = list(project.shortlist.select_related("creator"))
    brief = project.briefs.first()
    revision = latest_budget(project)
    plan = allocation(revision)
    summary = budget_for(brief, [package_cost(item) for item in items if item.included], plan)
    shortlist = [
        {
            "creatorId": str(item.creator_id),
            "handle": item.creator.handle,
            "rateMinor": item.rate_minor,
            "quoteMinor": item.quote_minor,
            "included": item.included,
            "posts": item.posts,
            "deadline": item.deadline.isoformat() if item.deadline else None,
            "paymentStatus": item.payment_status,
        }
        for item in items
    ]
    return {
        **stamp(project),
        "title": project.title,
        "artist": project.artist,
        "sourceUrl": project.source_url,
        "uploadId": str(project.upload_id) if project.upload_id else None,
        "filename": project.upload.filename if project.upload_id else None,
        "duration": project.upload.duration if project.upload_id else None,
        "tags": project.tags,
        "brief": history["briefs"][0] if history["briefs"] else None,
        "budget": {
            **summary,
            "version": budget_version(brief, revision, items),
            "plan": plan.model_dump(mode="json", by_alias=True) if plan else None,
        }
        if summary and brief
        else None,
        "shortlist": shortlist,
        **history,
    }


@transaction.atomic
def read_project(user: Actor, project_id: Identifier) -> JsonObject:
    """Authorize and lock the project while reading a consistent public payload."""
    return presentation(project_payload(owned(user, project_id, lock=True)))


@transaction.atomic
def read_history(user: Actor, project_id: Identifier) -> JsonObject:
    """Authorize and lock the project while reading its complete persisted history."""
    return presentation(history_payload(owned(user, project_id, lock=True)))


@transaction.atomic
def export_payload(user: Actor, project_id: Identifier) -> JsonObject:
    """Read an authorized project and redact internal fields from its export."""
    project = owned(user, project_id, lock=True)
    payload = project_payload(project)
    sources = [
        {
            **stamp(s),
            "creatorId": str(s.creator_id) if s.creator_id else None,
            "kind": s.kind,
            "endpoint": s.endpoint,
            "data": project_shape(s.data, SOURCE_SHAPES.get(s.kind, {})),
            "provenance": snapshot_provenance(s),
        }
        for s in project.snapshots.all()
    ]
    return presentation(
        {
            "project": payload,
            "history": {key: payload[key] for key in history_payload_keys()},
            "sources": sources,
        }
    )


def history_payload_keys() -> tuple[str, ...]:
    """List the supported historical record collections in export order."""
    return (
        "briefs",
        "searches",
        "campaigns",
        "drafts",
        "audiences",
        "ideaResearchRuns",
        "videoTemplates",
        "videoRenders",
        "videoJobs",
    )
