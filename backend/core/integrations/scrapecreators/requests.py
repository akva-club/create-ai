"""ScrapeCreators endpoints, credit costs and validated request parameters."""

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import ClassVar
from urllib.parse import quote

from backend.core.briefs.countries import valid_country_code
from backend.core.common.text import normalize_text
from backend.core.common.types import Identifier
from backend.core.common.validation import invalid

HANDLE_PATTERN = re.compile(r"[A-Za-z0-9._]{1,64}")


@dataclass(frozen=True)
class Endpoint:
    """Vendor route, its documented credit cost and the field reporting remaining credits."""

    path: str
    estimated_credits: int
    remaining_field: str = "credits_remaining"


class Endpoints:
    """Supported vendor routes."""

    USERS_SEARCH = Endpoint("/v1/tiktok/search/users", 1)
    PROFILE = Endpoint("/v1/tiktok/profile", 1)
    PROFILE_VIDEOS = Endpoint("/v3/tiktok/profile/videos", 1)
    KEYWORD_SEARCH = Endpoint("/v1/tiktok/search/keyword", 1)
    TRENDING_FEED = Endpoint("/v1/tiktok/get-trending-feed", 1)
    AUDIENCE = Endpoint("/v1/tiktok/user/audience", 26)
    CREDIT_BALANCE = Endpoint("/v1/account/credit-balance", 0, "creditCount")
    VIDEO = Endpoint("/v2/tiktok/video", 1)
    SONG = Endpoint("/v1/tiktok/song", 1)


class OperationCosts:
    """Upper credit bounds checked before composite operations."""

    SEARCH = 12
    EXPANDED_SEARCH = 24
    AUDIENCE = Endpoints.AUDIENCE.estimated_credits
    REFRESH_CREATOR = 2
    RESEARCH_PER_QUERY = 1


class TikTokUrls:
    """Public TikTok pages that snapshots describe."""

    BASE = "https://www.tiktok.com"

    @classmethod
    def profile(cls, handle: str) -> str:
        """Return the profile page URL."""
        return f"{cls.BASE}/@{quote(handle, safe='._')}"

    @classmethod
    def video(cls, handle: str | None, video_id: str) -> str:
        """Return the video page URL; the handle segment is empty when unknown."""
        return f"{cls.BASE}/@{quote(handle or '', safe='._')}/video/{video_id}"

    @classmethod
    def user_search(cls, query: str) -> str:
        """Return the user search page URL."""
        return f"{cls.BASE}/search/user?q={quote(query)}"

    @classmethod
    def video_search(cls, query: str) -> str:
        """Return the video search page URL."""
        return f"{cls.BASE}/search/video?q={quote(query)}"


@dataclass(frozen=True)
class ProviderRequest:
    """One validated vendor request; build it only through the factory methods."""

    endpoint: Endpoint
    params: dict[str, str] = field(default_factory=dict)

    SEARCH_QUERY_MAX: ClassVar[int] = 200
    RESEARCH_QUERY_MAX: ClassVar[int] = 180
    RESEARCH_DATE_POSTED: ClassVar[dict[int, str]] = {7: "this-week", 30: "this-month"}

    @staticmethod
    def clean_query(value: object, max_length: int) -> str:
        """Collapse whitespace; raise VALIDATION_ERROR unless 1..max_length characters remain."""
        if not isinstance(value, str):
            invalid("Query must be a string.")
        query = " ".join(value.split())
        if not 1 <= len(query) <= max_length:
            invalid(f"Query must be 1-{max_length} characters.")
        return query

    @staticmethod
    def clean_handle(value: object) -> str:
        """Strip ``@``; raise VALIDATION_ERROR unless the handle is 1-64 safe characters."""
        handle = value.strip().removeprefix("@") if isinstance(value, str) else ""
        if not HANDLE_PATTERN.fullmatch(handle):
            invalid("Invalid TikTok handle.")
        return handle

    @classmethod
    def users_search(cls, query: object) -> "ProviderRequest":
        """Build a creator search request."""
        return cls(Endpoints.USERS_SEARCH, {"query": cls.clean_query(query, cls.SEARCH_QUERY_MAX)})

    @classmethod
    def profile(cls, handle: object) -> "ProviderRequest":
        """Build a profile request; the vendor cache is never requested."""
        return cls(Endpoints.PROFILE, {"handle": cls.clean_handle(handle)})

    @classmethod
    def profile_videos(cls, handle: object) -> "ProviderRequest":
        """Build a request for the newest unpinned videos of a creator."""
        params = {
            "handle": cls.clean_handle(handle),
            "sort_by": "latest",
            "include_pinned": "false",
        }
        return cls(Endpoints.PROFILE_VIDEOS, params)

    @classmethod
    def references(cls, query: object, days: int = 7) -> "ProviderRequest":
        """Build a relevance-sorted keyword search over the selected time window."""
        if days not in cls.RESEARCH_DATE_POSTED:
            invalid("days must be 7 or 30.")
        params = {
            "query": cls.clean_query(query, cls.SEARCH_QUERY_MAX),
            "date_posted": cls.RESEARCH_DATE_POSTED[days],
            "sort_by": "relevance",
        }
        return cls(Endpoints.KEYWORD_SEARCH, params)

    @classmethod
    def research(cls, query: object, days: object) -> "ProviderRequest":
        """Build a most-liked keyword search over 7 or 30 days."""
        if isinstance(days, bool) or days not in cls.RESEARCH_DATE_POSTED:
            invalid("days must be 7 or 30.")
        params = {
            "query": cls.clean_query(query, cls.RESEARCH_QUERY_MAX),
            "date_posted": cls.RESEARCH_DATE_POSTED[days],
            "sort_by": "most-liked",
        }
        return cls(Endpoints.KEYWORD_SEARCH, params)

    @classmethod
    def trending_feed(cls, region: str) -> "ProviderRequest":
        """Select the proxy country for one feed page without implying post origin."""
        if not valid_country_code(region):
            invalid("Enter a two-letter ISO country code for the TikTok feed.")
        return cls(Endpoints.TRENDING_FEED, {"region": region})

    @classmethod
    def audience(cls, handle: object) -> "ProviderRequest":
        """Build an audience location estimate request (26 credits)."""
        return cls(Endpoints.AUDIENCE, {"handle": cls.clean_handle(handle)})

    @classmethod
    def credit_balance(cls) -> "ProviderRequest":
        """Build a free credit balance request."""
        return cls(Endpoints.CREDIT_BALANCE)

    @classmethod
    def track_video(cls, handle: str, video_id: str) -> "ProviderRequest":
        """Inspect one full TikTok video without downloading media or requesting inference."""
        if not re.fullmatch(r"[0-9]{10,30}", video_id):
            invalid("Invalid TikTok video ID.")
        return cls(Endpoints.VIDEO, {"url": TikTokUrls.video(cls.clean_handle(handle), video_id)})

    @classmethod
    def song(cls, clip_id: str) -> "ProviderRequest":
        """Read one sound clip by its exact platform identity; costs one provider credit."""
        if not re.fullmatch(r"[0-9]{10,30}", clip_id):
            invalid("Invalid TikTok sound ID.")
        return cls(Endpoints.SONG, {"clipId": clip_id})

    def cache_key(self, project_id: Identifier) -> str:
        """Hash endpoint, normalized params and project; keys are never shared across projects."""
        canonical = {
            "endpoint": self.endpoint.path,
            "params": {k: normalize_text(v) for k, v in sorted(self.params.items())},
            "project": str(project_id),
        }
        encoded = json.dumps(canonical, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return "sc:" + hashlib.sha256(encoded.encode()).hexdigest()

    def source_url(self) -> str:
        """Return the public TikTok page the snapshot describes."""
        if self.endpoint == Endpoints.VIDEO:
            return self.params["url"]
        if self.endpoint == Endpoints.SONG:
            return f"{TikTokUrls.BASE}/music/{self.params['clipId']}"
        if self.endpoint == Endpoints.USERS_SEARCH:
            return TikTokUrls.user_search(self.params["query"])
        if self.endpoint == Endpoints.KEYWORD_SEARCH:
            return TikTokUrls.video_search(self.params["query"])
        if "handle" in self.params:
            return TikTokUrls.profile(self.params["handle"])
        return f"{TikTokUrls.BASE}/"
