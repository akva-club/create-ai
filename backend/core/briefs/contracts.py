"""The validated structured brief persisted with each revision."""

from typing import NotRequired, TypedDict


class BriefData(TypedDict):
    promotion: NotRequired[str]
    freeText: str
    genre: str
    keywords: list[str]
    languages: list[str]
    targetCountries: list[str]
    targetRegion: str
    budgetMinor: int
    estimate: NotRequired[dict[str, int | str] | None]
    reserveBps: int
    startDate: str
    actions: NotRequired[dict[str, str]]
