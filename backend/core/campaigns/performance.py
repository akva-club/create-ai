"""Measure published posts only on request, and compare like-for-like observations."""

from collections import defaultdict
from datetime import datetime
from fractions import Fraction
from uuid import UUID

from django.utils import timezone
from pydantic import ValidationError

from backend.core.campaigns.contracts import CampaignResult, Learning, Observation, PlanItem
from backend.core.campaigns.planning import Goal
from backend.core.common.validation import invalid
from backend.core.errors import DomainError
from backend.core.intake.contracts import SourceTarget
from backend.core.intake.sources import source_target
from backend.core.integrations.scrapecreators.calls import AccountedCaller
from backend.core.integrations.scrapecreators.parsing import ResponseParser
from backend.core.integrations.scrapecreators.requests import ProviderRequest
from backend.core.projects.models import Project
from backend.core.videos.metrics import format_timestamp, parse_counter, parse_timestamp


def publication(url: str) -> SourceTarget:
    """Accept only a full public TikTok video URL and discard tracking parameters."""
    if not url.startswith("https://") or len(url.split()) != 1:
        invalid("Enter a full HTTPS TikTok video URL.")
    target = source_target(url)
    if not target or target.provider != "TikTok" or target.resource != "video":
        invalid("Enter a full TikTok video URL.")
    return target


def measure(caller: AccountedCaller, project: Project, operation_id: UUID, url: str) -> Observation:
    """Account for a TikTok lookup and reject mismatched or incomplete video data."""
    target = publication(url)
    request = ProviderRequest.track_video(target.handle or "", target.resource_id or "")
    response = caller.call(request, project=project, operation_id=operation_id)
    video = ResponseParser.video(response.payload.get("aweme_detail"))
    now = timezone.now()
    published = parse_timestamp(video["publishedAt"]) if video else None
    if (
        not video
        or video["url"].casefold() != target.url.casefold()
        or not published
        or published > now
        or video["views"] is None
    ):
        raise DomainError("SCHEMA_CHANGED", "TikTok did not return this video's public metrics.")
    return Observation(
        publishedAt=format_timestamp(published),
        observedAt=format_timestamp(now),
        views=video["views"],
        likes=video["likes"],
        comments=video["comments"],
        shares=video["shares"],
    )


def compare(results: list[CampaignResult], goal: Goal) -> Learning | None:
    """Rank distinct solo posts at the same hour of life, excluding ties and missing counters."""
    groups: dict[tuple[str, int], list[tuple[Fraction, PlanItem, str]]] = defaultdict(list)
    seen: set[str] = set()
    for result in results:
        scripts = {script.id: script for script in result.videoScripts}
        for item in result.planItems:
            observation = item.observation
            if item.creatorId or not observation or not item.videoUrl or item.status != "Published":
                continue
            target = publication(item.videoUrl)
            if not target.resource_id or target.resource_id in seen or not target.handle:
                continue
            seen.add(target.resource_id)
            elapsed = datetime.fromisoformat(observation.observedAt) - datetime.fromisoformat(
                observation.publishedAt
            )
            hours = int(elapsed.total_seconds() // 3600)
            views = parse_counter(observation.views)
            if views is None or hours < 1:
                continue
            score = Fraction(views)
            if goal == "Community":
                comments = parse_counter(observation.comments)
                if comments is None or not views:
                    continue
                score = Fraction(comments, views)
            groups[target.handle.casefold(), hours].append(
                (score, item, scripts[item.scriptId].hook)
            )
    for (_, hours), group in sorted(groups.items(), key=lambda pair: -len(pair[1])):
        if len(group) < 2:
            continue
        ranked = sorted(group, key=lambda row: row[0], reverse=True)
        if ranked[0][0] == ranked[1][0]:
            continue
        _, best, hook = ranked[0]
        return Learning(
            direction=best.direction,
            task=best.task,
            hook=hook,
            metric="Comments per view" if goal == "Community" else "Video views",
            ageHours=hours,
            sampleSize=len(group),
        )
    return None


def project_learning(
    project: Project,
    goal: Goal,
    *,
    measured: CampaignResult | None = None,
    run_id: UUID | None = None,
) -> Learning | None:
    """Compare the just-measured plan with other recent plans, ignoring archived calendars."""
    recent = project.campaigns.filter(status="OLLAMA", result__options__isnull=False)
    if run_id is not None:
        recent = recent.exclude(pk=run_id)
    results = [measured] if measured else []
    rows = recent.values_list("result", flat=True)[: 12 - len(results)]
    try:
        results.extend(CampaignResult.model_validate(row) for row in rows)
        return compare(results, goal)
    except (ValidationError, ValueError, KeyError) as error:
        raise DomainError("INVALID_STORED_DATA", "Invalid saved post observations.") from error
