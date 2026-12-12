"""Route inspected sources without treating a video's incidental audio as its subject."""

import re

from backend.core.briefs.promotion import Promotion
from backend.core.errors import DomainError
from backend.core.intake.contracts import SourceObservation

NEWS = re.compile(
    r"\b(?:news|breakingnews|worldnews|localnews|newsroom|headlines|current affairs|"
    r"live updates?|daily briefing|journalist|reporter|newscast|bulletin)\b",
    re.I,
)
LESSON = re.compile(
    r"\b(?:how to|howto|tutorials?|lessons?|step.by.step|educational?|explained|"
    r"learn to|teacher|teaching|explainer|course for beginners)\b",
    re.I,
)
BLOG = re.compile(
    r"\b(?:[a-z]*(?:blog|vlog)(?:s|ger|ging)?|day in (?:my|the) life|dayinmylife|"
    r"my routine|grwm|get ready with me|travel diary|storytime|lifestyle)\b",
    re.I,
)
MUSIC = re.compile(
    r"\b(?:official (?:music )?(?:video|audio|visuali[sz]er)|music video|lyrics?|"
    r"new single|my (?:new )?(?:song|track)|newmusic|newsong|musicvideo|"
    r"officialaudio|lyric video)\b",
    re.I,
)


def detect_promotion(source: SourceObservation) -> Promotion | None:
    """Return a supported format, leaving ambiguous videos for one explicit user choice."""
    if source.kind == "track":
        return Promotion.TRACK
    profile = source.kind == "tiktok_profile"
    # TikTok video titles and artists describe the sound. Use the caption and handle instead.
    channel = source.handle or source.artist or ""
    title = "" if source.handle and not profile else source.title or ""
    content = " ".join((title, source.description or "", source.bio or ""))
    if (
        source.kind == "video"
        and not source.handle
        and re.search(r"\bofficial (?:music )?(?:video|audio)\b", title, re.I)
    ):
        return Promotion.TRACK
    if NEWS.search(content) or NEWS.search(channel) or channel.lower().endswith("news"):
        return Promotion.NEWS
    if LESSON.search(content):
        return Promotion.EDUCATION
    if profile or BLOG.search(content) or BLOG.search(channel):
        return Promotion.BLOG
    if source.title and (MUSIC.search(content) or channel.lower().endswith(("vevo", " - topic"))):
        return Promotion.TRACK
    if re.search(r"\b(?:podcast|unboxing|product demo|gameplay|comedy sketch)\b", content, re.I):
        return Promotion.OTHER
    return None


def campaign_source(source: SourceObservation, promotion: Promotion) -> SourceObservation:
    """Select the campaign identity, excluding unrelated sound credits and artwork."""
    if promotion == Promotion.TRACK:
        if not source.title or source.kind == "tiktok_profile":
            raise DomainError("SOURCE_UNAVAILABLE", "This link has no identifiable track.")
        return source.model_copy(update={"kind": "track"})
    if source.kind == "video" and source.handle:
        caption = " ".join((source.description or "").split())
        return SourceObservation(
            kind="video",
            provider=source.provider,
            url=source.url,
            retrieved_at=source.retrieved_at,
            title=caption[:200].strip() or f"@{source.handle}",
            handle=source.handle,
            description=source.description,
        )
    if not source.title and source.handle:
        return source.model_copy(update={"title": f"@{source.handle}"})
    return source
