"""Research a release through one account-owned automatic Chromium session."""

import re
from hashlib import sha256
from urllib.parse import quote
from uuid import UUID, uuid4, uuid5

from django.db import transaction
from django.utils import timezone
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from backend.core.browser.contracts import BrowserControl, BrowserRequest, google_search
from backend.core.browser.results import original
from backend.core.common.text import normalize_text
from backend.core.common.types import Actor
from backend.core.errors import DomainError
from backend.core.intake.contracts import ArtistSource, SourceObservation
from backend.core.jobs import services
from backend.core.jobs.models import Job

MUSIC_CUE = re.compile(
    r"\b(genres?|albums?|singles?|musicians?|artists?|bands?|duo|collective|singer|"
    r"rapper|songwriter|producer|DJ|music|songs?|"
    r"listeners|streams|charts?|platinum|gold record|awards?|tours?|festivals?)\b",
    re.I,
)
DEMAND_CUE = re.compile(
    r"\b(sold|sales|platinum|gold record|monthly listeners|streams|number one|charts?|awards?)\b",
    re.I,
)
# Uploaded songs whose artist was identified from quoted web pages count as credited.
UPLOAD_PROVIDER = "Upload"
METRIC = re.compile(r"\b(sold|sales|monthly listeners|streams|copies)\b", re.I)


class ArtistSearch(BaseModel):
    """A pending search or a diagnostic consumed on the next draft request."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")
    job_id: UUID | None
    target: str
    code: str = ""
    message: str = ""


def search_terms(value: str) -> str:
    """Use bounded plain words from public metadata, excluding URL and search operators."""
    return " ".join(re.findall(r"\w+", value))[:120].strip()


def artist_hint(source: SourceObservation) -> str:
    """Prefer credited names. Use a matching channel or video prefix as a search clue only."""
    artist = source.artist or ""
    if source.provider == "YouTube":
        title = source.title or ""
        prefix, *rest = re.split(r"\s+[-–—]\s+", title, maxsplit=1)
        if rest:
            return prefix[:120].strip()
        artist = re.sub(r"(?:\s*-\s*Topic|VEVO)$", "", artist, flags=re.I)
        if normalize_text(artist) not in normalize_text(title):
            return ""
    return artist[:120].strip()


def recording_terms(source: SourceObservation) -> str:
    """Keep the main recording title for both Google and the result relevance check."""
    title = source.title or ""
    return search_terms(re.split(r"[([|]", title, maxsplit=1)[0]) or search_terms(title)


def artist_query(source: SourceObservation) -> str:
    """Look up missing Spotify credits first. Search public names without user prompts."""
    if source.provider == "Spotify" and not source.artist:
        return source.url.replace("/track/", "/embed/track/", 1)
    hint = search_terms(artist_hint(source))
    if hint:
        return google_search(f'"{hint}" music biography genre charts')
    return google_search(f"{recording_terms(source)} music")


def spotify_credit(job: Job, source: SourceObservation) -> str | None:
    """Accept an artist clue only from the exact Spotify embed for this recording."""
    target = artist_query(source)
    prefix = f"{source.title} - "
    for page in job.captures.filter(url=target)[:8]:
        if page.title.startswith(prefix) and page.title.endswith(" | Spotify"):
            artist = page.title.removeprefix(prefix).removesuffix(" | Spotify").strip()
            if artist and artist in page.text and source.title in page.text:
                return artist
    return None


def scope(source: SourceObservation) -> str:
    """Bind the job to this recording without adding private chat content to the query."""
    return "intake:" + sha256(source.url.encode()).hexdigest()


def start_search(
    actor: Actor, source: SourceObservation, key: UUID, query: str | None = None
) -> ArtistSearch:
    """Reserve bounded browser capacity while keeping paid metadata retryable on overload.

    ``query`` replaces the artist lookup, such as a search for a sung line.
    """
    target = query or artist_query(source)
    name = artist_hint(source)
    reference = None
    if name and search_terms(name):
        reference = "https://en.wikipedia.org/wiki/" + quote(name.replace(" ", "_"), safe="")
    elif source.provider == "YouTube":
        reference = source.url
    try:
        job = services.submit(
            actor,
            BrowserRequest(target=target, key=key),
            scope=scope(source),
            automatic=True,
            reference=reference,
            subject=name or recording_terms(source),
        )
    except DomainError as error:
        if error.code != "CAPACITY_LIMIT":
            raise
        return ArtistSearch(job_id=None, target=target, code=error.code, message=error.message)
    return ArtistSearch(job_id=job.pk, target=target)


def research_job(
    actor: Actor, source: SourceObservation, search: ArtistSearch, *, lock: bool = False
) -> Job:
    """Resolve the signed reference only for the owner and the exact recording."""
    if search.job_id is None:
        raise DomainError("VALIDATION_ERROR", "There is no active artist search.")
    job = services.owned(actor, search.job_id, lock=lock)
    if (
        job.input.get("scope") != scope(source)
        or job.input.get("automatic") is not True
        or job.input.get("target") != search.target
    ):
        raise DomainError("NOT_FOUND", "Artist research not found.")
    return job


def music_excerpt(text: str, identity: re.Pattern[str], title: str) -> str:
    """Keep distinct passages on identity, recording and demand, preserving source wording."""
    lines = [
        " ".join(line.split())
        for line in re.split(r"\n+|(?<=[.!?])\s+|(?<=\])\s+(?=[A-Z])", text)
        if len(line) > 24 and not re.match(r"For .+, see |This article is about ", line, re.I)
    ]
    leads = [
        line
        for line in lines
        if identity.search(normalize_text(line))
        and MUSIC_CUE.search(identity.sub("", normalize_text(line)))
    ]
    lead = max(leads, key=lambda line: bool(identity.match(normalize_text(line))), default=None)
    if lead is None:
        body = " ".join(lines)
        match = identity.search(normalize_text(body))
        if not match:
            return ""
        start = max(0, match.start() - 80)
        excerpt = body[start : start + 800].strip()
        return excerpt if MUSIC_CUE.search(identity.sub("", normalize_text(excerpt))) else ""
    recording = normalize_text(re.split(r"\s+[([]", title, maxsplit=1)[0])
    track = next((line for line in lines if recording and recording in normalize_text(line)), "")
    signals = [line for line in lines if DEMAND_CUE.search(line) and re.search(r"\d", line)]
    demand = max(signals, key=lambda line: bool(METRIC.search(line)), default="")
    selected = list(dict.fromkeys(line for line in (lead, track, demand) if line))
    limit = (800 - 3 * (len(selected) - 1)) // len(selected)
    return " … ".join(line[:limit].strip() for line in selected)


def artist_sources(job: Job, source: SourceObservation) -> list[ArtistSource]:
    """Select short music passages matching the performer or, when unknown, the recording."""
    name = artist_hint(source)
    if not name or (
        source.artist_role != "performer"
        and source.provider not in {"Spotify", "YouTube", UPLOAD_PROVIDER}
    ):
        name = source.title or ""
    words = re.findall(r"\w+", normalize_text(name))
    if not words:
        return []
    identity = re.compile(r"(?<!\w)" + r"\W+".join(map(re.escape, words)) + r"(?!\w)")
    title = source.title or ""
    if source.provider == "YouTube":
        title = re.split(r"\s+[-–—]\s+", title, maxsplit=1)[-1]
    found: dict[str, ArtistSource] = {}
    for page in job.captures.order_by("created_at")[:8]:
        if not original(page) or page.url in found:
            continue
        passage = music_excerpt(page.text, identity, title)
        if not passage:
            continue
        found[page.url] = ArtistSource(
            title=page.title, url=page.url, observed_at=page.created_at.isoformat(), excerpt=passage
        )
        if len(found) == 3:
            break
    return list(found.values())


def advance_search(
    actor: Actor, source: SourceObservation, search: ArtistSearch, action: str | None
) -> ArtistSearch | None:
    """Use only successful matches. A failed search defaults to the original metadata."""
    if action == "retry":
        if not search.code:
            raise DomainError("VALIDATION_ERROR", "This search is still running.")
        key = uuid5(search.job_id, "retry") if search.job_id else uuid4()
        return start_search(actor, source, key)
    if search.code:
        return None
    if action == "skip":
        with transaction.atomic():
            job = research_job(actor, source, search, lock=True)
            if job.status not in services.TERMINAL:
                services.control(
                    actor, job.id, BrowserControl(action="cancel", epoch=job.epoch, key=uuid4())
                )
        return None
    job = research_job(actor, source, search)
    if job.status == Job.Status.SUCCEEDED:
        missing_credit = source.provider == "Spotify" and not source.artist
        if missing_credit and search.target == artist_query(source):
            if artist := spotify_credit(job, source):
                candidate = source.model_copy(update={"artist": artist})
                return start_search(actor, candidate, uuid5(job.pk, "artist"))
            search.code = "NO_ARTIST_CREDIT"
            search.message = "Spotify did not identify an artist for this track."
            return search
        candidate = source
        if missing_credit:
            candidate = source.model_copy(update={"artist": job.input["subject"]})
        matches = artist_sources(job, candidate)
        if matches:
            if missing_credit:
                source.artist = candidate.artist
                source.artist_role = "unknown"
                source.missing_fields = [key for key in source.missing_fields if key != "artist"]
            source.artist_sources = matches
            return None
        search.code = "NO_ARTIST_SOURCES"
        search.message = "No inspected music page matched this release."
    elif job.status in services.TERMINAL or job.deadline <= timezone.now():
        search.code = job.error_code or (
            job.status if job.status in services.TERMINAL else Job.Status.EXPIRED
        )
        search.message = job.error or "Artist research ended without a usable result."
    return search
