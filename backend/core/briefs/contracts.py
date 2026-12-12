"""The validated structured brief persisted with each revision."""

from typing import NotRequired, TypedDict


class BriefData(TypedDict):
    freeText: str
    genre: str
    keywords: list[str]
    languages: list[str]
    targetCountries: list[str]
    targetRegion: str
    budgetMinor: int
    reserveBps: int
    startDate: str
    actions: NotRequired[dict[str, str]]
