"""Owner-scoped marketing commands and bounded workspace reads."""

from collections.abc import Callable
from uuid import UUID

from django.db import transaction
from django.urls import reverse
from pydantic import ValidationError

from backend.core.common.types import Actor, JsonObject
from backend.core.common.validation import invalid
from backend.core.errors import DomainError
from backend.core.integrations.ollama import CopyGenerator
from backend.core.marketing.contracts import (
    DailyResult,
    Disable,
    Discover,
    FindTrends,
    Generate,
    MarketingAction,
    Publish,
    Strategy,
    TrackPlacement,
)
from backend.core.marketing.discovery import discover, research, save_placement
from backend.core.marketing.evidence import TrendEvidence, example_digest
from backend.core.marketing.links import publish
from backend.core.marketing.models import (
    ListeningPage,
    MarketingPlan,
    MarketingResult,
    MarketingSearch,
)
from backend.core.marketing.strategy import current, generate
from backend.core.marketing.trends import TrendSource, find_trends
from backend.core.projects.services import owned


def apply_action(
    actor: Actor,
    project_id: UUID,
    brief_id: UUID,
    request: MarketingAction,
    generator: Callable[[], CopyGenerator],
    source: Callable[[], TrendSource],
) -> None:
    """Authorize writes on the latest revision and keep external I/O outside transactions."""
    if isinstance(request, FindTrends):
        find_trends(actor, owned(actor, project_id), brief_id, request.search, source)
        return
    if isinstance(request, Generate):
        project = owned(actor, project_id)
        generate(actor, project, current(project, brief_id), generator)
        return
    with transaction.atomic():
        project = owned(actor, project_id, lock=True)
        brief = current(project, brief_id)
        if isinstance(request, Discover):
            discover(actor, brief, request)
        elif isinstance(request, TrackPlacement):
            save_placement(actor, brief, request)
        elif isinstance(request, DailyResult):
            MarketingResult.objects.update_or_create(
                brief=brief,
                channel=request.channel,
                day=request.day,
                defaults=request.model_dump(exclude={"action", "channel", "day"}),
            )
        elif isinstance(request, Publish):
            publish(brief, request)
        elif isinstance(request, Disable):
            if not ListeningPage.objects.filter(pk=request.page_id, brief__project=project).update(
                active=False
            ):
                invalid("This listening page is unavailable.")


def progress(actor: Actor, project_id: UUID, brief_id: UUID, job_id: UUID) -> JsonObject:
    """Keep polls cheap and scoped to the current brief without fetching page bodies."""
    brief = current(owned(actor, project_id), brief_id)
    status = (
        MarketingSearch.objects.filter(job__owner=actor, brief=brief, job_id=job_id)
        .values_list("job__status", flat=True)
        .first()
    )
    if not status:
        invalid("Research is unavailable for this release.")
    return {"status": status}


def present_plan(plan: MarketingPlan | None, trends: TrendEvidence) -> JsonObject | None:
    """Expose only contracted strategy fields, keeping corrupted plans out of the UI."""
    if not plan:
        return None
    try:
        copy = Strategy.model_validate(plan.content)
    except ValidationError as error:
        raise DomainError("INVALID_STORED_DATA", "Invalid saved marketing plan.") from error
    digest = example_digest(trends.examples())
    return {
        "createdAt": plan.created_at.isoformat(),
        "canUpdateFromTrends": bool(digest and plan.trend_digest != digest),
        "strategy": copy.model_dump(mode="json", by_alias=True),
    }


def workspace(actor: Actor, project_id: UUID, brief_id: UUID) -> JsonObject:
    """Read saved materials without admission, generation, public lookups or provider costs."""
    project = owned(actor, project_id)
    brief = current(project, brief_id)
    plan = MarketingPlan.objects.filter(brief=brief).first()
    trends = TrendEvidence.read(brief)
    records = MarketingResult.objects.filter(brief=brief)[:365]
    pages = (
        ListeningPage.objects.filter(brief__project=project, active=True)
        .select_related("brief")
        .prefetch_related("destinations")
    )
    return {
        "briefId": str(brief.pk),
        "plan": present_plan(plan, trends),
        "trends": [sample.present() for sample in trends.samples],
        "trendWarning": trends.damaged,
        **research(actor, project, brief),
        "results": [
            DailyResult.model_validate(
                {
                    "action": "result",
                    **{
                        name: getattr(row, name)
                        for name in DailyResult.model_fields
                        if name != "action"
                    },
                }
            ).model_dump(mode="json", by_alias=True)
            for row in records
        ],
        "links": [
            {
                "id": str(page.pk),
                "briefVersion": page.brief.version,
                "channel": page.channel,
                "path": reverse("marketing-listen", args=[page.pk]),
                "destinations": [
                    {
                        "service": item.service,
                        "url": item.url,
                        "clicks": item.clicks,
                    }
                    for item in page.destinations.all()
                ],
            }
            for page in pages
        ],
    }
