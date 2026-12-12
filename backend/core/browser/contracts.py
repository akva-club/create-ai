"""Validated browser commands and public navigation policy."""

import ipaddress
from typing import Literal
from urllib.parse import quote, urlencode, urlsplit
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.core.errors import DomainError

GOOGLE_SEARCH = "https://www.google.com/search?"
BING_SEARCH = "https://www.bing.com/search?"


def google_search(query: str) -> str:
    """Encode public artist terms as a single Google query, without search operators from URLs."""
    return GOOGLE_SEARCH + urlencode({"q": query, "hl": "en"})


def public_host(host: str) -> bool:
    """Reject nonpublic literals and local names; the egress proxy validates DNS answers."""
    host = host.rstrip(".").lower()
    if not host or "%" in host or host == "localhost" or host.endswith((".localhost", ".local")):
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return "." in host and all(part and len(part) <= 63 for part in host.split("."))
    return address.is_global and not getattr(address, "ipv4_mapped", None)


def navigation_url(target: str) -> str:
    """Resolve free-form browser guidance or validate an explicit public HTTPS target."""
    if not target.lower().startswith(("https:", "http:")):
        if "://" in target:
            raise DomainError("UNSAFE_URL", "Only public HTTPS pages are supported.")
        return BING_SEARCH + "q=" + quote(target) + "&setlang=en"
    try:
        parsed = urlsplit(target)
        valid = (
            parsed.scheme == "https"
            and parsed.hostname
            and public_host(parsed.hostname)
            and parsed.port in (None, 443)
            and not parsed.username
            and not parsed.password
        )
    except ValueError:
        valid = False
    if not valid:
        raise DomainError("UNSAFE_URL", "Only public HTTPS pages on port 443 are supported.")
    return target


class BrowserRequest(BaseModel):
    """One explicitly submitted search or reference with a client retry identity."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    target: str = Field(min_length=1, max_length=2000)
    key: UUID

    @model_validator(mode="after")
    def validate_target(self) -> "BrowserRequest":
        """Reject unsafe navigation before accepting durable work."""
        navigation_url(self.target)
        return self


class BrowserControl(BaseModel):
    """An epoch-checked lifecycle command or an idempotent revised search/reference."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["pause", "resume", "cancel", "finish", "guide"]
    epoch: int = Field(ge=0)
    key: UUID
    target: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def validate_guidance(self) -> "BrowserControl":
        """Require a concrete query/reference for guidance and no ignored target otherwise."""
        if self.action == "guide":
            if not self.target:
                raise ValueError("Guidance requires a search query or HTTPS reference.")
            navigation_url(self.target)
        elif self.target:
            raise ValueError("Only guidance accepts a target.")
        return self
