"""Explicitly published listening pages with canonical service links and aggregate counts."""

from uuid import UUID

from django.db.models import F
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.urls import reverse
from django.utils.html import format_html, format_html_join
from django.views.decorators.http import require_GET

from backend.core.api.http import http_error
from backend.core.briefs.models import BriefRevision
from backend.core.common.validation import invalid
from backend.core.errors import DomainError
from backend.core.intake.sources import source_target
from backend.core.marketing.contracts import Publish
from backend.core.marketing.models import ListeningDestination, ListeningPage


def publish(brief: BriefRevision, request: Publish) -> None:
    """Save only supported track destinations, canonicalized before publishing or counting."""
    links: dict[str, str] = {}
    for url in request.urls:
        target = source_target(url)
        if not target or target.kind == "tiktok_profile" or target.provider in links:
            invalid("Use one supported track URL per music service.")
        links[target.provider] = target.url
    page, created = ListeningPage.objects.get_or_create(
        key=request.key, defaults={"brief": brief, "channel": request.channel}
    )
    if not created:
        if (
            page.brief_id != brief.pk
            or page.channel != request.channel
            or dict(page.destinations.values_list("service", "url")) != links
        ):
            raise DomainError("IDEMPOTENCY_CONFLICT", "Use a new key for a different link.")
        return
    ListeningDestination.objects.bulk_create(
        [ListeningDestination(page=page, service=name, url=url) for name, url in links.items()]
    )


@require_GET
def listen(request: HttpRequest, page_id: UUID) -> HttpResponse:
    """Show only the release name, artist and destination names for a public active page."""
    page = (
        ListeningPage.objects.select_related("brief__project")
        .filter(pk=page_id, active=True)
        .first()
    )
    if page is None:
        return http_error("NOT_FOUND", "This listening page is unavailable.", 404)
    project = page.brief.project
    options = format_html_join(
        "",
        '<a href="{}" rel="nofollow noreferrer">Listen on {}</a>',
        (
            (reverse("marketing-click", args=[page_id, item.pk]), item.service)
            for item in page.destinations.order_by("service")
        ),
    )
    body = format_html(
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>{} · AKVA CLUB</title><style>"
        "body{{background:#111110;color:#efebe3;font:16px system-ui;margin:12vh auto;"
        "width:min(88%,440px);overflow-wrap:anywhere}}"
        "a{{display:block;background:#252522;color:inherit;text-decoration:none;"
        "border-radius:12px;padding:18px;margin:12px 0}}a:hover,a:focus{{background:#941d30}}"
        "</style><main><small>AKVA CLUB</small><h1>{}</h1><p>{}</p>{}</main></html>",
        project.title,
        project.title,
        project.artist,
        options,
    )
    response = HttpResponse(body)
    response["Cache-Control"] = "no-store"
    response["X-Robots-Tag"] = "noindex, nofollow"
    response["Referrer-Policy"] = "no-referrer"
    return response


@require_GET
def click(request: HttpRequest, page_id: UUID, destination_id: UUID) -> HttpResponse:
    """Count outbound requests atomically and redirect only to the stored service URL."""
    query = ListeningDestination.objects.filter(
        pk=destination_id, page_id=page_id, page__active=True
    )
    item = query.first()
    if item is None or not query.update(clicks=F("clicks") + 1):
        return http_error("NOT_FOUND", "This listening page is unavailable.", 404)
    response = HttpResponseRedirect(item.url)
    response["Cache-Control"] = "no-store"
    response["Referrer-Policy"] = "no-referrer"
    return response
