"""Recognize supported URLs without fetching arbitrary user-selected endpoints."""

import re
from urllib.parse import parse_qs, urlencode, urlsplit

from backend.core.errors import DomainError
from backend.core.intake.contracts import SourceTarget
from backend.core.integrations.scrapecreators.requests import ProviderRequest, TikTokUrls

URL_PATTERN = re.compile(r"https?://[^\s<>]+", re.IGNORECASE)


def source_target(text: str) -> SourceTarget | None:
    """Select one canonical source; reject unsupported URLs, credentials, and custom ports."""
    urls = URL_PATTERN.findall(text)
    if not urls:
        return None
    if len(urls) != 1:
        raise DomainError("VALIDATION_ERROR", "Inspect one source URL at a time.")
    raw = urls[0].rstrip(".,!;)")
    try:
        url = urlsplit(raw)
        port = url.port
    except ValueError:
        raise DomainError("VALIDATION_ERROR", "Invalid source URL.") from None
    if url.username or url.password or port not in {None, 80, 443} or len(raw) > 2000:
        raise DomainError(
            "VALIDATION_ERROR", "Use a public source URL without credentials or ports."
        )
    host = (url.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    parts = url.path.strip("/").split("/")
    query = parse_qs(url.query)
    if host == "tiktok.com" and len(parts) == 1 and parts[0].startswith("@"):
        handle = ProviderRequest.clean_handle(parts[0])
        return SourceTarget(
            "tiktok_profile",
            "TikTok",
            TikTokUrls.profile(handle),
            handle=handle,
            resource="profile",
        )
    if (
        host == "tiktok.com"
        and len(parts) == 3
        and parts[0].startswith("@")
        and parts[1] == "video"
        and re.fullmatch(r"[0-9]{10,30}", parts[2])
    ):
        handle = ProviderRequest.clean_handle(parts[0])
        return SourceTarget(
            "video",
            "TikTok",
            TikTokUrls.video(handle, parts[2]),
            handle=handle,
            resource="video",
            resource_id=parts[2],
        )
    if host == "tiktok.com" and len(parts) == 2 and parts[0] == "music":
        sound = re.fullmatch(r"(?:.+-)?([0-9]{10,30})", parts[1])
        if sound:
            return SourceTarget(
                "track",
                "TikTok",
                "https://www.tiktok.com/music/" + parts[1],
                resource="sound",
                resource_id=sound[1],
            )
    if host in {"open.spotify.com", "play.spotify.com"}:
        path = parts[1:] if parts[0].startswith("intl-") else parts
        if len(path) == 2 and path[0] == "track" and re.fullmatch(r"[A-Za-z0-9]+", path[1]):
            canonical = f"https://open.spotify.com/track/{path[1]}"
            return SourceTarget(
                "track",
                "Spotify",
                canonical,
                "https://open.spotify.com/oembed?" + urlencode({"url": canonical}),
            )
    if host in {"youtube.com", "music.youtube.com", "youtu.be"}:
        video = parts[0] if host == "youtu.be" else query.get("v", [""])[0]
        if len(parts) == 2 and parts[0] in {"shorts", "embed", "live"}:
            video = parts[1]
        if re.fullmatch(r"[\w-]{11}", video):
            canonical = "https://www.youtube.com/watch?" + urlencode({"v": video})
            return SourceTarget(
                "video",
                "YouTube",
                canonical,
                "https://www.youtube.com/oembed?" + urlencode({"format": "json", "url": canonical}),
                resource="video",
            )
    if host == "music.apple.com" and len(parts) >= 3 and re.fullmatch(r"[A-Za-z]{2}", parts[0]):
        track_id = query.get("i", [""])[0]
        if parts[1] == "song":
            track_id = parts[-1]
        if re.fullmatch(r"[0-9]+", track_id):
            canonical = f"https://music.apple.com/{parts[0]}/song/{track_id}"
            return SourceTarget(
                "track",
                "Apple Music",
                canonical,
                "https://itunes.apple.com/lookup?"
                + urlencode({"id": track_id, "country": parts[0]}),
            )
    if host == "soundcloud.com" and len(parts) == 2 and all(parts):
        canonical = "https://soundcloud.com/" + "/".join(parts)
        return SourceTarget(
            "track",
            "SoundCloud",
            canonical,
            "https://soundcloud.com/oembed?" + urlencode({"format": "json", "url": canonical}),
        )
    raise DomainError(
        "UNSUPPORTED_SOURCE",
        "Use a YouTube video, a Spotify, Apple Music or SoundCloud track, "
        "or a full TikTok video, sound or profile URL.",
    )
