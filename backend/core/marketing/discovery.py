"""Rank original captures by observable signals and keep editorial review separate."""

import re
from operator import itemgetter
from urllib.parse import urlsplit

from django.db.models import Q

from backend.core.briefs.models import BriefRevision
from backend.core.browser.contracts import BrowserRequest, navigation_url
from backend.core.browser.models import PageCapture
from backend.core.browser.results import original
from backend.core.common.text import Keywords
from backend.core.common.types import Actor, JsonObject
from backend.core.common.validation import invalid
from backend.core.jobs import services
from backend.core.jobs.models import JobEvent
from backend.core.marketing.contracts import Discover, TrackPlacement
from backend.core.marketing.models import MarketingSearch, Placement
from backend.core.projects.models import Project

EMAIL = re.compile(r"\b[\w.+-]{1,64}@[\w.-]{1,120}\.[a-zA-Z]{2,20}\b")
SUBMIT = re.compile(
    r"\b(submit(?:ting)?|submissions?|applications?|pitch(?:es)?|send (?:your|us)|"
    r"accepting|contact|demo policy|apply)\b",
    re.I,
)
PRICE = re.compile(r"(?:[€$£]\s*\d|\d\s*(?:USD|EUR|GBP)\b|\bfree (?:submission|to submit))", re.I)


def discover(actor: Actor, brief: BriefRevision, request: Discover) -> None:
    """Bind the sandboxed job to this release in the caller's short write transaction."""
    browser = BrowserRequest(target=request.target, key=request.key)
    job = services.submit(
        actor, browser, scope=f"{brief.pk}:{request.channel}", automatic=request.automatic
    )
    MarketingSearch.objects.get_or_create(brief=brief, job=job, channel=request.channel)


def save_placement(actor: Actor, brief: BriefRevision, request: TrackPlacement) -> None:
    """Allow only original captures collected by the same account for this revision."""
    capture = PageCapture.objects.filter(
        pk=request.capture_id, job__owner=actor, job__marketingsearch__brief=brief
    ).first()
    if not capture or not original(capture):
        invalid("Select an inspected page from this release.")
    Placement.objects.update_or_create(
        capture=capture, defaults=request.model_dump(exclude={"action", "capture_id"})
    )


def excerpt(text: str, match: re.Match[str] | None) -> str:
    """Keep enough source text around a cue to reveal conditions and negation."""
    start = max(0, match.start() - 70) if match else 0
    return text[start : start + 215].strip()


TACTICS = {
    "Remix": re.compile(r"\b(remix(?:es)?|duets?|stems?)\b", re.I),
    "Participation": re.compile(r"\b(challenge|fan videos?|user.generated|UGC)\b", re.I),
    "Teaser": re.compile(r"\b(teasers?|snippets?|pre.saves?)\b", re.I),
    "Collaboration": re.compile(r"\b(collabs?|collaborat\w+|partnerships?)\b", re.I),
    "Live session": re.compile(r"\b(live (?:shows?|sets?|sessions?)|livestreams?)\b", re.I),
    "Playlist": re.compile(r"\bplaylists?\b", re.I),
}


def opportunity(capture: PageCapture, keywords: Keywords, release: Keywords) -> JsonObject:
    """Score observable signals only, without inferring cost, eligibility or audience size."""
    text = " ".join(capture.text.split())
    matches = keywords.matched([capture.title, text])
    names = release.matched([capture.title, text])
    comparisons = capture.job.marketingsearch.channel in ("Similar artists", "Trends")
    tactics = []
    if comparisons:
        for label, pattern in TACTICS.items():
            if match := pattern.search(text):
                tactics.append({"label": label, "excerpt": excerpt(text, match)})
    email, submit, price = EMAIL.search(text), SUBMIT.search(text), PRICE.search(text)
    score = min(len(matches), 2) + int(bool(submit)) + int(bool(email))
    saved = getattr(capture, "placement", None)
    return {
        "captureId": str(capture.pk),
        "title": capture.title or urlsplit(capture.url).hostname,
        "url": capture.url,
        "observedAt": capture.created_at.isoformat(),
        "channel": capture.job.marketingsearch.channel,
        "matches": matches,
        "releaseMatches": names,
        "tactics": tactics,
        "score": score,
        "contact": email[0] if email else None,
        "submissionCue": bool(submit),
        "excerpt": excerpt(text, submit),
        "priceExcerpt": excerpt(text, price) if price else None,
        "placement": {
            "stage": saved.stage,
            "notes": saved.notes,
            "pitch": saved.pitch,
            "costMinor": saved.cost_minor,
        }
        if saved
        else None,
    }


def research(actor: Actor, project: Project, brief: BriefRevision) -> JsonObject:
    """Show recent searches and preserve tracked placements beyond the discovery window."""
    searches = list(
        MarketingSearch.objects.filter(brief=brief, job__owner=actor).select_related("job")[:12]
    )
    ids = [row.job_id for row in searches]
    errors = list(JobEvent.objects.filter(job_id__in=ids, kind="source_error"))
    captures = (
        PageCapture.objects.filter(
            Q(job_id__in=ids) | Q(placement__isnull=False),
            job__owner=actor,
            job__marketingsearch__brief=brief,
        )
        .select_related("job__marketingsearch", "placement")
        .order_by("placement__created_at", "-created_at")[:180]
    )
    keywords = Keywords([brief.data["genre"][:100], *brief.data["keywords"][:8]])
    release = Keywords([project.artist, project.title])
    entries: list[JsonObject] = []
    # Each search links to the same review card for a URL, including older tracked placements.
    by_url: dict[str, str] = {}
    results = {job_id: set[str]() for job_id in ids}
    for capture in captures:
        if not original(capture):
            continue
        if capture.url not in by_url:
            entries.append(opportunity(capture, keywords, release))
            by_url[capture.url] = str(capture.pk)
        if capture.job_id in results:
            results[capture.job_id].add(by_url[capture.url])
    return {
        "searches": [
            {
                "jobId": str(row.job_id),
                "requestKey": str(row.job.idempotency_key),
                "captureIds": sorted(results[row.job_id]),
                "channel": row.channel,
                "query": row.job.input["target"],
                "url": navigation_url(row.job.input["target"]),
                "status": row.job.status,
                "code": row.job.error_code,
                "automatic": row.job.input["automatic"],
                "message": row.job.error,
                "createdAt": row.created_at.isoformat(),
                "skipped": sum(event.job_id == row.job_id for event in errors),
            }
            for row in searches
        ],
        "opportunities": sorted(entries, key=itemgetter("score"), reverse=True),
    }
