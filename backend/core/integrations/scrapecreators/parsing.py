"""Normalize ScrapeCreators envelopes into creator, video and audience data."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from pydantic import JsonValue

from backend.core.common.types import JsonObject
from backend.core.errors import DomainError
from backend.core.integrations.scrapecreators.errors import ACCOUNT_PRIVATE, SCHEMA_CHANGED
from backend.core.integrations.scrapecreators.requests import HANDLE_PATTERN, TikTokUrls
from backend.core.videos.metrics import format_timestamp


class FieldParser:
    """Strict conversions of vendor values; anything unexpected is unknown (None)."""

    DIGITS = re.compile(r"[0-9]+")
    PERCENT = re.compile(r"\s*([0-9]+(?:\.[0-9]+)?)\s*%?\s*")

    @classmethod
    def external_id(cls, value: JsonValue) -> str | None:
        """Return a positive numeric ID as an exact string."""
        if isinstance(value, bool):
            return None
        if isinstance(value, int) and value > 0:
            return str(value)
        if isinstance(value, str) and cls.DIGITS.fullmatch(value) and value.strip("0"):
            return value
        return None

    @classmethod
    def counter(cls, value: JsonValue) -> str | None:
        """Return a non-negative counter as an exact decimal string."""
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            return str(value) if value >= 0 else None
        if isinstance(value, str) and cls.DIGITS.fullmatch(value):
            return str(int(value))
        return None

    @classmethod
    def unix_time(cls, value: JsonValue) -> str | None:
        """Return a positive Unix timestamp as ISO-8601 UTC."""
        seconds = int(value) if isinstance(value, str) and cls.DIGITS.fullmatch(value) else value
        if isinstance(seconds, bool) or not isinstance(seconds, int) or seconds <= 0:
            return None
        try:
            return format_timestamp(datetime.fromtimestamp(seconds, UTC))
        except (OverflowError, OSError, ValueError):
            return None

    @staticmethod
    def text(value: JsonValue) -> str | None:
        """Return the value when it is a string."""
        return value if isinstance(value, str) else None

    @staticmethod
    def image_url(primary: JsonValue, *alternatives: JsonValue) -> str | None:
        """Return the first HTTPS image URL from strings or ``{"url_list": [...]}`` objects."""
        for value in (primary, *alternatives):
            candidates = value.get("url_list") if isinstance(value, dict) else [value]
            for url in candidates if isinstance(candidates, list) else []:
                if isinstance(url, str) and url.startswith("https://") and len(url) <= 2000:
                    return url
        return None

    @staticmethod
    def handle(value: JsonValue) -> str | None:
        """Return a safe handle without ``@``."""
        if not isinstance(value, str):
            return None
        handle = value.removeprefix("@")
        return handle if HANDLE_PATTERN.fullmatch(handle) else None

    @classmethod
    def share(cls, value: JsonValue) -> Decimal | None:
        """Convert ``"15.96%"`` or ``15.96`` to ``Decimal("0.1596")``; reject values over 100."""
        if isinstance(value, bool):
            return None
        if isinstance(value, int | float):
            text = repr(value)
        elif isinstance(value, str) and (match := cls.PERCENT.fullmatch(value)):
            text = match.group(1)
        else:
            return None
        try:
            percent = Decimal(text)
        except InvalidOperation:
            return None
        if not percent.is_finite() or not 0 <= percent <= 100:
            return None
        return percent / 100


@dataclass(frozen=True)
class VideoPage:
    """One bounded page of normalized videos, deduplicated within the page."""

    videos: list[JsonObject]
    returned_count: int
    duplicate_count: int
    invalid_count: int


def _object(value: JsonValue) -> JsonObject:
    """Return the value when it is a JSON object, else an empty object."""
    return value if isinstance(value, dict) else {}


class ResponseParser:
    """Explicit envelope branches; an unknown envelope raises SCHEMA_CHANGED."""

    MAX_VIDEOS_PER_PAGE = 30
    MAX_AUDIENCE_TOTAL = Decimal("1.0001")
    COUNTRY = re.compile(r"[A-Z]{2}")

    @staticmethod
    def schema_changed(detail: str) -> DomainError:
        """Build the SCHEMA_CHANGED error for an unexpected envelope."""
        return DomainError(SCHEMA_CHANGED, f"Unexpected provider response: {detail}.")

    @staticmethod
    def creator(
        *,
        provider_id: JsonValue,
        handle: JsonValue,
        nickname: JsonValue,
        bio: JsonValue,
        followers: JsonValue,
        avatar: str | None,
    ) -> JsonObject | None:
        """Return a creator snapshot, or None without a valid ID and handle."""
        creator_id = FieldParser.external_id(provider_id)
        clean = FieldParser.handle(handle)
        if creator_id is None or clean is None:
            return None
        display_name = FieldParser.text(nickname)
        bio_text = FieldParser.text(bio)
        follower_count = FieldParser.counter(followers)
        known = {
            "displayName": bool(display_name),
            "bio": bio_text is not None,
            "followerCount": follower_count is not None,
        }
        return {
            "providerId": creator_id,
            "handle": clean,
            "displayName": display_name or clean,
            "bio": bio_text or "",
            "profileUrl": TikTokUrls.profile(clean),
            "followerCount": follower_count,
            "avatarUrl": avatar,
            "missingFields": [name for name, present in known.items() if not present],
        }

    @staticmethod
    def video(row: JsonValue, fallback_handle: str | None = None) -> JsonObject | None:
        """Return a video snapshot, or None without a valid video ID."""
        if not isinstance(row, dict):
            return None
        video_id = FieldParser.external_id(row.get("aweme_id"))
        if video_id is None:
            return None
        author = _object(row.get("author"))
        stats = _object(row.get("statistics"))
        handle = FieldParser.handle(author.get("unique_id")) or fallback_handle
        data: JsonObject = {
            "providerVideoId": video_id,
            "creatorId": FieldParser.external_id(author.get("uid")),
            "url": TikTokUrls.video(handle, video_id),
            "caption": FieldParser.text(row.get("desc")),
            "publishedAt": FieldParser.unix_time(row.get("create_time")),
            "views": FieldParser.counter(stats.get("play_count")),
            "likes": FieldParser.counter(stats.get("digg_count")),
            "comments": FieldParser.counter(stats.get("comment_count")),
            "shares": FieldParser.counter(stats.get("share_count")),
        }
        data["missingFields"] = [name for name, value in data.items() if value is None]
        data["caption"] = data["caption"] or ""
        video = _object(row.get("video"))
        images = _object(row.get("image_post_info")).get("images")
        slide = _object(images[0]) if isinstance(images, list) and images else {}
        data["coverUrl"] = FieldParser.image_url(
            video.get("cover"),
            video.get("origin_cover"),
            slide.get("thumbnail"),
            video.get("dynamic_cover"),
        )
        return data

    def users(self, payload: Mapping[str, JsonValue]) -> list[JsonObject]:
        """Parse a users search page, keeping the first row per creator."""
        rows = next(
            (payload[key] for key in ("users", "user_list") if isinstance(payload.get(key), list)),
            None,
        )
        if not isinstance(rows, list):
            raise self.schema_changed("users search without users/user_list")
        creators: dict[str, JsonObject] = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            info = _object(row["user_info"]) if isinstance(row.get("user_info"), dict) else row
            creator = self.creator(
                provider_id=info.get("uid", info.get("id")),
                handle=info.get("unique_id", info.get("uniqueId")),
                nickname=info.get("nickname"),
                bio=info.get("signature"),
                followers=info.get("follower_count"),
                avatar=FieldParser.image_url(
                    info.get("avatar_medium"),
                    info.get("avatar_thumb"),
                    info.get("avatar_larger"),
                    info.get("avatarMedium"),
                    info.get("avatarThumb"),
                ),
            )
            if creator:
                creators.setdefault(str(creator["providerId"]), creator)
        if rows and not creators:
            raise self.schema_changed("users search rows without uid/unique_id")
        return list(creators.values())

    def profile(self, payload: Mapping[str, JsonValue]) -> JsonObject:
        """Parse a profile response."""
        user = payload.get("user")
        if not isinstance(user, dict):
            raise self.schema_changed("profile without user")
        stats = _object(payload.get("stats"))
        creator = self.creator(
            provider_id=user.get("id", user.get("uid")),
            handle=user.get("uniqueId", user.get("unique_id")),
            nickname=user.get("nickname"),
            bio=user.get("signature"),
            followers=stats.get("followerCount"),
            avatar=FieldParser.image_url(
                user.get("avatarMedium"), user.get("avatarThumb"), user.get("avatarLarger")
            ),
        )
        if creator is None:
            raise self.schema_changed("profile without id/uniqueId")
        creator["followingCount"] = FieldParser.counter(stats.get("followingCount"))
        creator["likeCount"] = FieldParser.counter(stats.get("heartCount", stats.get("heart")))
        verified = user.get("verified")
        creator["verified"] = verified if isinstance(verified, bool) else None
        return creator

    def profile_videos(
        self, payload: Mapping[str, JsonValue], handle: str | None = None
    ) -> VideoPage:
        """Parse one page of creator videos; ``handle`` fills missing author handles.

        Raises ACCOUNT_PRIVATE when the vendor reports a private account, which has
        no video list.
        """
        if payload.get("account_private") is True:
            raise DomainError(ACCOUNT_PRIVATE, "The creator's account is private.")
        return self._page(self._list(payload, "aweme_list"), handle)

    def trending_feed(self, payload: Mapping[str, JsonValue]) -> VideoPage:
        """Read the trending feed in provider order, retaining the actual author per post."""
        return self._page(self._list(payload, "aweme_list"))

    def keyword_videos(self, payload: Mapping[str, JsonValue]) -> VideoPage:
        """Parse one page of keyword search results."""
        rows: list[JsonValue] = [
            row["aweme_info"]
            if isinstance(row, dict) and isinstance(row.get("aweme_info"), dict)
            else row
            for row in self._list(payload, "search_item_list")
        ]
        return self._page(rows)

    def audience(self, payload: Mapping[str, JsonValue]) -> JsonObject:
        """Parse a provider audience estimate; missing countries are unknown, not 0%.

        The provider rounds each share, so its listed shares can add up to more than
        100%. Such a total is scaled back to 100% and reported in ``missingFields``.
        """
        rows = payload.get("audienceLocations")
        if not isinstance(rows, list):
            raise self.schema_changed("audience without audienceLocations")
        shares: dict[str, Decimal] = {}
        conflicts: set[str] = set()
        invalid = 0
        for row in rows:
            fields = _object(row)
            code = fields.get("countryCode")
            code = code.strip().upper() if isinstance(code, str) else ""
            share = FieldParser.share(fields.get("percentage"))
            if not self.COUNTRY.fullmatch(code) or share is None:
                invalid += 1
            elif code in shares and shares[code] != share:
                conflicts.add(code)
            else:
                shares[code] = share
        for code in conflicts:
            del shares[code]
        total = sum(shares.values(), Decimal(0))
        missing: list[JsonValue] = []
        if total > self.MAX_AUDIENCE_TOTAL:
            shares = {code: share / total for code, share in shares.items()}
            missing.append("countries.normalizedTotal")
        if invalid:
            missing.append("countries.invalidRows")
        if conflicts:
            missing.append("countries.conflictingDuplicates")
        ordered = sorted(shares.items(), key=lambda item: (-item[1], item[0]))
        return {
            "countries": [{"countryCode": code, "share": float(share)} for code, share in ordered],
            "measurementWindow": None,
            "coverage": "UNKNOWN",
            "completeness": "PARTIAL",
            "verification": "PROVIDER_ESTIMATE",
            "missingFields": missing,
        }

    def _list(self, payload: Mapping[str, JsonValue], key: str) -> list[JsonValue]:
        """Return the rows under ``key``; null is an empty page, absence is schema drift."""
        if key not in payload:
            raise self.schema_changed(f"response without {key}")
        rows = payload[key]
        if rows is None:
            return []
        if not isinstance(rows, list):
            raise self.schema_changed(f"response without {key}")
        return rows

    def _page(self, rows: list[JsonValue], fallback_handle: str | None = None) -> VideoPage:
        """Normalize, bound and deduplicate video rows."""
        normalized, invalid = [], 0
        for row in rows:
            video = self.video(row, fallback_handle)
            if video is None:
                invalid += 1
            elif len(normalized) < self.MAX_VIDEOS_PER_PAGE:
                normalized.append(video)
        if rows and not normalized:
            raise self.schema_changed("video rows without aweme_id")
        unique: dict[str, JsonObject] = {}
        for video in normalized:
            unique.setdefault(str(video["providerVideoId"]), video)
        return VideoPage(
            videos=list(unique.values()),
            returned_count=len(normalized),
            duplicate_count=len(normalized) - len(unique),
            invalid_count=invalid,
        )
