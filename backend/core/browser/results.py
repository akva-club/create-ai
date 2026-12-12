"""Select bounded direct HTTPS destinations from an untrusted search page."""

import base64
import re
from binascii import Error
from urllib.parse import parse_qs, unquote, urlsplit

from pydantic import JsonValue

from backend.core.browser.contracts import navigation_url
from backend.core.browser.models import PageCapture
from backend.core.common.text import normalize_text
from backend.core.errors import DomainError


def is_search_host(url: str) -> bool:
    """Keep search and tracking pages out of original-source evidence."""
    host = (urlsplit(url).hostname or "").lower().rstrip(".")
    return host in {"bing.com", "google.com"} or host.endswith((".bing.com", ".google.com"))


def original(capture: PageCapture) -> bool:
    """Keep only captured public HTTPS pages with text, excluding search results."""
    try:
        return (
            capture.url.startswith("https://")
            and navigation_url(capture.url) == capture.url
            and not is_search_host(capture.url)
            and "\\" not in capture.url
            and bool(capture.text.strip())
        )
    except DomainError:
        return False


def subject_key(text: str) -> str:
    """Match names across punctuation, spacing and URL slugs."""
    return re.sub(r"[\W_]", "", normalize_text(text))


def result_url(url: str) -> str:
    """Unwrap only known result redirects locally before validating the destination."""
    parsed = urlsplit(url)
    if parsed.hostname in {"www.google.com", "google.com"} and parsed.path == "/url":
        params = parse_qs(parsed.query)
        return (params.get("url") or params.get("q") or [""])[0]
    if parsed.hostname in {"www.bing.com", "bing.com"} and parsed.path == "/ck/a":
        encoded = parse_qs(parsed.query).get("u", [""])[0]
        if encoded.startswith("a1"):
            return base64.urlsafe_b64decode(encoded[2:] + "===").decode()
    return url


def destinations(links: JsonValue, subject: str = "") -> list[str]:
    """Validate up to three distinct public pages matching the optional subject."""
    selected: list[str] = []
    required = subject_key(subject)
    if not isinstance(links, list):
        return selected
    for link in links[:5]:
        if not isinstance(link, dict) or not isinstance(url := link.get("url"), str):
            continue
        try:
            if len(url) > 4000:
                continue
            url = result_url(url)
            if required and (
                required not in subject_key(str(link.get("title", "")))
                and required not in subject_key(unquote(url))
            ):
                continue
            if (
                len(url) <= 2000
                and url.startswith("https://")
                and "\\" not in url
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
