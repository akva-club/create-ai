"""The open release tab as the chat model sees it: compact, read-only saved data."""

from collections import Counter

from django.db.models import Sum

from backend.core.briefs.models import BriefRevision
from backend.core.briefs.proposals import Section, hundredths
from backend.core.campaigns.serialization import campaign_payload
from backend.core.common.types import JsonObject
from backend.core.creators.budget import allocation, budget_for, latest_budget, package_cost
from backend.core.creators.serialization import search_payload
from backend.core.marketing.models import MarketingPlan, MarketingResult, Placement
from backend.core.marketing.services import present_plan
from backend.core.projects.models import Project
from backend.core.research.serialization import research_payload

ITEMS = 6
TEXT = 200
STRATEGY_FIELDS = ("positioning", "launch", "organic", "paid", "measurement", "cta")


def clip(text: str | None, limit: int = TEXT) -> str | None:
    """Shorten saved text so one tab stays a small part of the prompt."""
    return None if text is None else text[:limit]


def euros(minor: int | None) -> int | float | None:
    """Show an amount in euros, the unit the chat uses, keeping unknown amounts null."""
    return None if minor is None else hundredths(minor)


def tab_view(project: Project, section: Section) -> JsonObject:
    """Return the saved data the user sees on ``section``, reading the database only."""
    brief = project.briefs.first()
    match section:
        case "creators":
            return creators_tab(project)
        case "plan":
            return plan_tab(project)
        case "budget":
            return budget_tab(project, brief)
        case "video":
            return video_tab(project)
        case "marketing":
            return marketing_tab(brief)


def creators_tab(project: Project) -> JsonObject:
    """Summarize the shortlist and the best matches of the latest creator search."""
    items = list(project.shortlist.select_related("creator"))
    latest = project.searches.select_related("brief").first()
    search = search_payload(latest) if latest else None
    matches = (
        [m for m in search["matches"] if m["videoProvenance"] and not m["inactive"]]
        if search
        else []
    )
    return {
        "shortlistCount": len(items),
        "shortlist": [
            {
                "handle": item.creator.handle,
                "rateEur": euros(item.rate_minor),
                "quoteEur": euros(item.quote_minor),
                "included": item.included,
                "posts": item.posts,
                "paymentStatus": item.payment_status,
            }
            for item in items[:ITEMS]
        ],
        "latestSearch": {
            "query": search["query"],
            "status": search["status"],
            "matchCount": len(matches),
            "topMatches": [
                {
                    "handle": match["profile"]["handle"],
                    "followers": match["profile"]["followerCount"],
                    "contentFitScore": match["contentFitScore"],
                    "medianViews": match["medianViews"],
                    "medianEr": match["medianEr"],
                    "inactive": match["inactive"],
                    "warnings": match["warnings"][:2],
                }
                for match in matches[:ITEMS]
            ],
        }
        if search
        else None,
    }


def plan_tab(project: Project) -> JsonObject:
    """Summarize the latest content plan: its status, strategy, posts and scripts."""
    latest = project.campaigns.first()
    if latest is None:
        return {"plan": None}
    run = campaign_payload(latest)
    result = run["result"]
    return {
        "status": run["status"],
        "error": clip(run["error"]) or None,
        "strategy": clip(result["strategy"], 400) if result else None,
        "targetPosts": result["targetPosts"] if result else None,
        "postCount": len(result["planItems"]) if result else 0,
        "posts": [
            {
                "date": item["date"],
                "task": clip(item["task"]),
                "status": item["status"],
                "metric": item["metric"],
            }
            for item in (result["planItems"] if result else [])[:ITEMS]
        ],
        "scripts": [
            {"hook": clip(script["hook"]), "caption": clip(script["caption"])}
            for script in (result["videoScripts"] if result else [])[:3]
        ],
    }


def budget_tab(project: Project, brief: BriefRevision | None) -> JsonObject:
    """Summarize the spendable budget, known costs and the saved category split."""
    items = list(project.shortlist.all())
    plan = allocation(latest_budget(project))
    rates = [package_cost(item) for item in items if item.included]
    summary = budget_for(brief, rates, plan)
    if summary is None:
        return {"budget": None}
    return {
        "budgetEur": euros(summary["budgetMinor"]),
        "reserveEur": euros(summary["reserveMinor"]),
        "afterReserveEur": euros(summary["budgetMinor"] - summary["reserveMinor"]),
        "knownCostsEur": euros(summary["knownCostsMinor"]),
        "creatorCostsEur": euros(sum(rate for rate in rates if rate is not None)),
        "remainingEur": euros(summary["remainingMinor"]),
        "unknownRates": summary["unknownRates"],
        "withinKnownBudget": summary["withinKnownBudget"],
        "splitPercent": {
            "creators": plan.creators,
            "ads": plan.ads,
            "production": plan.production,
            "promo": plan.promo,
        }
        if plan
        else None,
        "expenses": [
            {
                "title": expense.title,
                "category": expense.category,
                "day": expense.day,
                "amountEur": euros(expense.amount_minor),
            }
            for expense in (plan.expenses if plan else [])[:ITEMS]
        ],
    }


def video_tab(project: Project) -> JsonObject:
    """Summarize the latest video idea research and its best ideas."""
    latest = project.idea_research_runs.select_related("brief").first()
    if latest is None:
        return {"research": None}
    run = research_payload(latest)
    data = run["data"]
    return {
        "status": run["status"],
        "queries": run["queries"][:ITEMS],
        "sampleSize": data["stats"]["sampleSize"] if data else None,
        "ideas": [
            {"title": clip(idea["title"]), "hook": clip(idea["hook"]), "score": idea["score"]}
            for idea in (data["ideas"] if data else [])[:ITEMS]
        ],
    }


def marketing_tab(brief: BriefRevision | None) -> JsonObject:
    """Summarize the marketing strategy, tracked placements and reported results."""
    if brief is None:
        return {"marketing": None}
    plan = present_plan(MarketingPlan.objects.filter(brief=brief).first())
    stages = Counter(
        Placement.objects.filter(capture__job__marketingsearch__brief=brief).values_list(
            "stage", flat=True
        )
    )
    results = (
        MarketingResult.objects.filter(brief=brief)
        .values("channel")
        .annotate(spend=Sum("spend_minor"), clicks=Sum("clicks"), listeners=Sum("listeners"))
        .order_by("-spend")[:ITEMS]
    )
    return {
        "strategy": {name: clip(plan["strategy"][name]) for name in STRATEGY_FIELDS}
        if plan
        else None,
        "placementsByStage": dict(stages),
        "resultsByChannel": [
            {
                "channel": row["channel"],
                "spendEur": euros(row["spend"]),
                "clicks": row["clicks"],
                "listeners": row["listeners"],
            }
            for row in results
        ],
    }
