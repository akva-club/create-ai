"""The validated structured brief persisted with each revision."""

from typing import TypedDict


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
