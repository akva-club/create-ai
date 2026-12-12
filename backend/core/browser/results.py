"""Select bounded direct HTTPS destinations from an untrusted search page."""

import base64
from binascii import Error
from urllib.parse import parse_qs, urlsplit

from pydantic import JsonValue

from backend.core.browser.contracts import navigation_url
from backend.core.errors import DomainError


def is_search_host(url: str) -> bool:
    """Keep search and tracking pages out of original-source evidence."""
    host = (urlsplit(url).hostname or "").lower().rstrip(".")
    return host == "bing.com" or host.endswith(".bing.com")


def destinations(links: JsonValue) -> list[str]:
    """Resolve Bing result wrappers locally and validate up to three distinct public pages."""
    selected: list[str] = []
    if not isinstance(links, list):
        return selected
    for link in links[:5]:
        if not isinstance(link, dict) or not isinstance(url := link.get("url"), str):
            continue
        try:
            if len(url) > 4000:
                continue
            if is_search_host(url):
                encoded = parse_qs(urlsplit(url).query).get("u", [""])[0]
                if not encoded.startswith("a1"):
                    continue
                url = base64.urlsafe_b64decode(encoded[2:] + "===").decode()
            if (
                len(url) <= 2000
                and url.startswith("https://")
                and not is_search_host(url)
                and url not in selected
                and navigation_url(url) == url
            ):
                selected.append(url)
        except (ValueError, Error, DomainError):
            continue
        if len(selected) == 3:
            break
    return selected
