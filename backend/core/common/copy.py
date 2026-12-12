"""Rules for generated English copy shared by campaign and research validation."""

import re

UNSUPPORTED_CLAIM = re.compile(
    r"\d|[@€$£%]|\b(?:eur|usd|gbp|roi|bps|followers?|views?|likes|shares|"
    r"engagement|reach|guarantee\w*|viral\w*|million\w*|billion\w*|"
    r"euros?|pounds?)\b",
    re.IGNORECASE,
)
PLACEHOLDER = re.compile(
    r"\{[^}]*\}|<[^>]+>|\[[^\]]+\]|\b(?:todo|tbd|placeholder|lorem ipsum)\b|"
    r"ignore (?:previous|all)|system (?:prompt|message)|as an ai|"
    r"source captions are untrusted|adapt only strategy|allowed_evidence_ids|"
    r"do not produce handles|return (?:only )?json",
    re.IGNORECASE,
)


def normalized_words(text: str) -> str:
    """Return casefolded words joined by spaces, for source-copy detection."""
    return " ".join(re.findall(r"\w+", text.casefold()))


def is_english(text: str) -> bool:
    """Return False when the text contains non-ASCII letters."""
    return not any(c.isalpha() and not c.isascii() for c in text)
