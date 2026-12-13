"""Select bounded direct HTTPS destinations from an untrusted search page."""

import base64
import re
from binascii import Error
from urllib.parse import parse_qs, unquote, urlsplit

from pydantic import JsonValue

from backend.core.browser.contracts import navigation_url
from backend.core.browser.models import PageCapture
from backend.core.common.text import normalize_text
from backend.core.common.types import JsonObject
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


class SearchResults:
    """Keep the viewer's public links and automatic visits on the same validated results."""

    def __init__(self, links: JsonValue, subject: str = "", *, query: str = "") -> None:
        """Filter redirects, duplicates, unsafe links and unrelated hits before publishing."""
        self._titles: dict[str, str] = {}
        required = subject_key(subject)
        terms = set(re.findall(r"[^\W_]{4,}", normalize_text(query)))
        if not isinstance(links, list):
            return
        for link in links[:10]:
            if not isinstance(link, dict) or not isinstance(url := link.get("url"), str):
                continue
            try:
                if len(url) > 4000:
                    continue
                url = result_url(url)
                if (
                    len(url) > 2000
                    or not url.startswith("https://")
                    or "\\" in url
                    or is_search_host(url)
                    or url in self._titles
                    or navigation_url(url) != url
                ):
                    continue
            except (ValueError, Error, DomainError):
                continue
            title = str(link.get("title", ""))[:200].strip()
            decoded = unquote(url)
            if (
                required
                and required not in subject_key(title)
                and required not in subject_key(decoded)
            ):
                continue
            if terms:
                preview = normalize_text(f"{title} {link.get('snippet', '')} {decoded}")
                if not any(term in preview for term in terms):
                    continue
            self._titles[url] = title or url

    def destinations(self) -> list[str]:
        """Reserve automatic visits for the first three eligible originals."""
        return list(self._titles)[:3]

    def event(self) -> JsonObject:
        """Expose direct public links without forwarding snippets or tracking redirects."""
        return {"results": [{"url": url, "title": title} for url, title in self._titles.items()]}
