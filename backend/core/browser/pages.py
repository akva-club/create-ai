"""Recognize public page content and access barriers before collecting evidence."""

import re
from urllib.parse import urlsplit

from playwright.async_api import Page

from backend.core.errors import DomainError

CHALLENGE = (
    ":is(#captcha-form, #challenge-form, #b_captcha, #b_captcha_container, "
    "#b_challenge, .b_captcha, #cf-challenge-running, #challenge-running):visible"
)
SEARCH_CHALLENGE = (
    f"{CHALLENGE}, :is(iframe[title='reCAPTCHA'], iframe[src*='challenges.cloudflare.com']):visible"
)
SEARCH_BARRIER = f"{SEARCH_CHALLENGE}, :is(#b_results .b_no, #b_no):visible"
VERIFICATION = re.compile(
    r"verify (?:that )?you(?: are|'re) (?:a )?human|confirm (?:that )?you(?: are|'re) human|"
    r"verify (?:that )?you(?: are|'re) not a (?:robot|bot)|i(?: am|'m) not a robot|"
    r"our systems have detected unusual traffic|checking (?:your browser|if the site connection)|"
    r"performing security verification|complete the (?:security check|captcha)|"
    r"solve the (?:puzzle|challenge) (?:below |to )|one last step to finish your search",
    re.I,
)
NO_RESULTS = re.compile(
    r"there are no results for|no results (?:found )?for|did not match any documents|"
    r"we did not find results for",
    re.I,
)


def wikipedia_article(url: str) -> bool:
    """Limit article extraction to Wikipedia's own public article paths."""
    parsed = urlsplit(url)
    return (parsed.hostname or "").endswith(".wikipedia.org") and parsed.path.startswith("/wiki/")


def check_response(url: str, status: int, *, search: bool) -> None:
    """Reject verification redirects and unsuccessful responses before reading their content."""
    code = "SEARCH_BLOCKED" if search else "SOURCE_BLOCKED"
    site = "The search engine" if search else "This site"
    if url.startswith(("https://www.google.com/sorry/", "https://consent.google.com/")):
        raise DomainError(code, "Google requires verification or consent before continuing.")
    if status == 429:
        raise DomainError(code, f"{site} limited requests. Try again later.")
    if status == 403:
        raise DomainError(code, f"{site} denied access to Chromium.")
    if status >= 400:
        raise DomainError("SOURCE_UNAVAILABLE", "The source did not return a successful page.")


async def check_page(page: Page, *, search: bool) -> None:
    """Reject visible interstitials, including HTTP 200 challenges on original sources."""
    title, introduction = await page.evaluate(
        """() => [document.title, (document.body?.innerText ?? '').trim().slice(0, 1200)]"""
    )
    text = introduction.replace("’", "'")
    if (
        await page.locator(SEARCH_CHALLENGE if search else CHALLENGE).count()
        or re.match(
            r"^(?:just a moment\b|verify you are human|captcha$|attention required!.*cloudflare)",
            title,
            re.I,
        )
        or (len(text) < 1200 and VERIFICATION.search(text[:600]))
    ):
        site = "The search engine" if search else "This site"
        raise DomainError(
            "SEARCH_BLOCKED" if search else "SOURCE_BLOCKED",
            f"{site} requires human verification before Chromium can read this page.",
        )
    if search and NO_RESULTS.search(text):
        raise DomainError("SEARCH_NO_RESULTS", "The search engine found no matches for this query.")
