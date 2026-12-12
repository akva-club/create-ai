"""Remove contact details from untrusted text before it reaches the model."""

import re

URL = re.compile(r"(?i)\b(?:https?://|www\.)\S+")
EMAIL = re.compile(r"(?i)\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
HANDLE = re.compile(r"(?<![\w@])@[\w.]{2,}")
PHONE = re.compile(r"(?<!\w)\+?\d[\d ().-]{7,}\d(?!\w)")
PHONE_MIN_DIGITS = 9


def redact(text: str) -> str:
    """Replace URLs, emails, @handles and phone numbers (9+ digits) with markers."""
    text = URL.sub("[link]", text)
    text = EMAIL.sub("[email]", text)
    text = HANDLE.sub("@[handle]", text)
    return PHONE.sub(
        lambda m: (
            "[phone]" if sum(c.isdigit() for c in m.group()) >= PHONE_MIN_DIGITS else m.group()
        ),
        text,
    )
