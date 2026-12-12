"""Bounded source inspection using public metadata and the existing TikTok ledger."""

import json
from collections.abc import Callable
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener
from uuid import uuid4

from django.utils import timezone
from pydantic import JsonValue

from backend.core.common.types import JsonObject
from backend.core.errors import DomainError
from backend.core.intake.contracts import SourceObservation, SourceTarget
from backend.core.integrations.http import RefuseRedirects
from backend.core.integrations.scrapecreators.calls import AccountedCaller
from backend.core.integrations.scrapecreators.parsing import ResponseParser
from backend.core.integrations.scrapecreators.requests import ProviderRequest


def metadata_text(value: JsonValue) -> str | None:
    """Normalize an optional provider string; reject oversized fields explicitly."""
    if not isinstance(value, str) or not value.strip():
        return None
    if len(value) > 2000:
        raise DomainError("SCHEMA_CHANGED", "A metadata field exceeds the supported size.")
    return value.strip()


class PublicSourceReader:
    """Reuse a redirect-free metadata transport and lazily require paid provider credentials."""

    MAX_RESPONSE_BYTES = 1024 * 1024

    def __init__(self, caller: Callable[[], AccountedCaller], parser: ResponseParser) -> None:
        """Construct dependencies without contacting sources or requiring unused provider keys."""
        self.caller = caller
        self.parser = parser
        self.opener = build_opener(RefuseRedirects)

    def inspect(self, target: SourceTarget) -> SourceObservation:
        """Read a supported link and expose only known, attributed fields."""
        if target.provider == "TikTok" and target.kind != "tiktok_profile":
            return self._tiktok_media(target)
        if target.kind == "tiktok_profile":
            if target.handle is None:
                raise DomainError("VALIDATION_ERROR", "A TikTok profile handle is required.")
            response = self.caller().call(
                ProviderRequest.profile(target.handle), project=None, operation_id=uuid4()
            )
            profile = self.parser.profile(response.payload)
            observed = timezone.now()
            return SourceObservation(
                kind=target.kind,
                provider="ScrapeCreators",
                url=target.url,
                retrieved_at=observed.isoformat(),
                title=metadata_text(profile.get("displayName")),
                handle=metadata_text(profile.get("handle")),
                provider_id=metadata_text(profile.get("providerId")),
                bio=None if "bio" in profile["missingFields"] else str(profile["bio"]),
                follower_count=metadata_text(profile.get("followerCount")),
                missing_fields=[str(name) for name in profile["missingFields"]],
            )
        if target.metadata_url is None:
            raise DomainError(
                "UNSUPPORTED_SOURCE", "This track has no supported metadata endpoint."
            )
        payload = self._fetch(target.metadata_url)
        if target.provider == "Apple Music":
            results = payload.get("results")
            if not isinstance(results, list) or not results or not isinstance(results[0], dict):
                raise DomainError("SOURCE_UNAVAILABLE", "Apple Music returned no track metadata.")
            data = results[0]
            title = metadata_text(data.get("trackName"))
            artist = metadata_text(data.get("artistName"))
            cover = metadata_text(data.get("artworkUrl100"))
            album = metadata_text(data.get("collectionName"))
            genre = metadata_text(data.get("primaryGenreName"))
            duration = data.get("trackTimeMillis")
            duration_ms = (
                duration
                if isinstance(duration, int) and not isinstance(duration, bool) and duration >= 0
                else None
            )
            release_date = metadata_text(data.get("releaseDate"))
        else:
            title = metadata_text(payload.get("title"))
            artist = metadata_text(payload.get("author_name"))
            cover = metadata_text(payload.get("thumbnail_url"))
            album, genre, duration_ms, release_date = None, None, None, None
        if not title:
            raise DomainError("SOURCE_UNAVAILABLE", "The provider returned no title.")
        if cover and (urlsplit(cover).scheme != "https" or not urlsplit(cover).hostname):
            cover = None
        fields = {
            "artist": artist,
            "coverUrl": cover,
            "album": album,
            "genre": genre,
            "durationMs": duration_ms,
            "releaseDate": release_date,
        }
        return SourceObservation(
            kind=target.kind,
            provider=target.provider,
            url=target.url,
            retrieved_at=timezone.now().isoformat(),
            title=title,
            artist=artist,
            cover_url=cover,
            album=album,
            genre=genre,
            duration_ms=duration_ms,
            release_date=release_date,
            artist_role="performer"
            if target.provider == "Apple Music" and artist
            else "uploader"
            if artist
            else "unknown",
            description=metadata_text(payload.get("description")),
            missing_fields=[name for name, value in fields.items() if value is None],
        )

    def _tiktok_media(self, target: SourceTarget) -> SourceObservation:
        """Read the actual sound metadata; never identify a song from its video's caption."""
        if target.resource_id is None:
            raise DomainError("VALIDATION_ERROR", "A TikTok resource ID is required.")
        request = (
            ProviderRequest.track_video(target.handle or "", target.resource_id)
            if target.resource == "video"
            else ProviderRequest.song(target.resource_id)
        )
        response = self.caller().call(request, project=None, operation_id=uuid4())
        payload = response.payload
        detail = payload.get("aweme_detail") if target.resource == "video" else payload
        if not isinstance(detail, dict):
            raise DomainError("SCHEMA_CHANGED", "TikTok returned no video details.")
        music = detail.get("music" if target.resource == "video" else "music_info")
        video = target.resource == "video"
        caption = metadata_text(detail.get("desc")) if video else None
        if not isinstance(music, dict) or not (title := metadata_text(music.get("title"))):
            if video and caption:
                return SourceObservation(
                    kind="video",
                    provider="ScrapeCreators",
                    url=target.url,
                    retrieved_at=timezone.now().isoformat(),
                    description=caption,
                    handle=target.handle,
                )
            raise DomainError(
                "SOURCE_UNAVAILABLE", "The source has no identifiable sound metadata."
            )
        cover_data = music.get("cover_medium")
        covers = cover_data.get("url_list") if isinstance(cover_data, dict) else None
        cover = metadata_text(covers[0]) if isinstance(covers, list) and covers else None
        if cover and urlsplit(cover).scheme != "https":
            cover = None
        duration = music.get("duration")
        duration_ms = duration * 1000 if type(duration) is int and duration >= 0 else None
        track_id = music.get("id_str")
        if not isinstance(track_id, str) or not track_id.isdecimal():
            track_id = str(music["id"]) if type(music.get("id")) is int else None
        artist = metadata_text(music.get("author"))
        observation = SourceObservation(
            kind="video" if video else "track",
            handle=target.handle if video else None,
            provider="ScrapeCreators",
            url=target.url,
            retrieved_at=timezone.now().isoformat(),
            title=title,
            artist=artist,
            artist_role="performer" if music.get("is_author_artist") is True else "unknown",
            album=metadata_text(music.get("album")),
            cover_url=cover,
            duration_ms=duration_ms,
            track_id=track_id,
            description=caption,
        )
        observation.missing_fields = [
            key
            for key in ("artist", "genre", "releaseDate", "album", "durationMs", "coverUrl")
            if observation.model_dump(by_alias=True)[key] is None
        ]
        return observation

    def _fetch(self, url: str) -> JsonObject:
        """Fetch one fixed provider endpoint with a ten-second timeout and no redirects."""
        request = Request(
            url, headers={"Accept": "application/json", "User-Agent": "AKVA-CLUB/1.0"}
        )
        try:
            with self.opener.open(request, timeout=10) as response:
                body = response.read(self.MAX_RESPONSE_BYTES + 1)
            if len(body) > self.MAX_RESPONSE_BYTES:
                raise DomainError("SOURCE_UNAVAILABLE", "The metadata response exceeds the limit.")
            payload = json.loads(body)
        except HTTPError as error:
            raise DomainError(
                "SOURCE_UNAVAILABLE", f"Metadata provider returned HTTP {error.code}."
            ) from error
        except (OSError, HTTPException) as error:
            raise DomainError(
                "SOURCE_UNAVAILABLE", "The metadata provider is unavailable."
            ) from error
        except ValueError as error:
            raise DomainError(
                "SCHEMA_CHANGED", "The metadata provider returned invalid JSON."
            ) from error
        if not isinstance(payload, dict):
            raise DomainError("SCHEMA_CHANGED", "The metadata provider returned an invalid object.")
        return payload
