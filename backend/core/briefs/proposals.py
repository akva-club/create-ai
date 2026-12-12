"""Structured recommendations for a release and optional changes requested in chat."""

import re
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from pydantic.alias_generators import to_camel

from backend.core.briefs.countries import valid_country_code
from backend.core.common.types import JsonObject
from backend.core.common.validation import MAX_MONEY

type Section = Literal["creators", "plan", "budget", "video", "marketing"]
type Action = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=12, max_length=400)
]
type Topic = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
type Keywords = Annotated[list[Topic], Field(min_length=1, max_length=8)]
type Languages = Annotated[list[Topic], Field(min_length=1, max_length=5)]
type Country = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
type Countries = Annotated[list[Country], Field(min_length=1, max_length=5)]
type Money = Annotated[int, Field(ge=0, le=MAX_MONEY, strict=True)]
type Reserve = Annotated[int, Field(ge=0, le=10000, strict=True)]
type Euros = Annotated[int, Field(ge=0, le=MAX_MONEY // 100, strict=True)]
type Percent = Annotated[int, Field(ge=0, le=100, strict=True)]

RESERVE_MENTION = re.compile(
    r"%|\b(?:reserve|buffer|contingency|bps|percent|basis points)\b", re.IGNORECASE
)


def actionable(value: str) -> str:
    """Reject numeric allocations, labels and counts in place of card instructions."""
    if sum(word.isalpha() for word in value.split()) < 2:
        raise ValueError("Each card needs an actionable sentence.")
    return value


def market_codes(values: list[str]) -> list[str]:
    """Accept only actual campaign markets, excluding regions and unknown codes."""
    values = ["GB" if value == "UK" else value for value in values]
    if any(not valid_country_code(value) for value in values):
        raise ValueError("Countries must use uppercase ISO alpha-2 codes.")
    return values


class BriefActions(BaseModel):
    """One specific proposed next step for each release card."""

    model_config = ConfigDict(extra="forbid")
    creators: Action
    plan: Action
    budget: Action
    video: Action
    marketing: Action

    @field_validator("*")
    @classmethod
    def actionable_text(cls, value: str) -> str:
        """Require an instruction, not a number or a label, on every card."""
        return actionable(value)


class ReleaseBrief(BaseModel):
    """A complete planning scenario, separate from verified recording metadata."""

    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, extra="forbid", str_strip_whitespace=True
    )
    free_text: Action
    genre: str = Field(min_length=1, max_length=200)
    keywords: Keywords
    languages: Languages
    target_countries: Countries
    target_region: str = Field(default="", max_length=200)
    budget_minor: Money
    reserve_bps: Reserve
    start_date: date
    actions: BriefActions

    @field_validator("target_countries")
    @classmethod
    def country_codes(cls, values: list[str]) -> list[str]:
        """Accept only actual campaign markets, excluding regions and unknown codes."""
        return market_codes(values)

    @field_validator("start_date", mode="before")
    @classmethod
    def calendar_date(cls, value: object) -> date:
        """Require a real calendar date and allow room for a seven-day plan."""
        if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
            raise ValueError("The date must use YYYY-MM-DD.")
        start = date.fromisoformat(value)
        if (date.max - start).days < 6:
            raise ValueError("The date must allow a full week.")
        return start

    def writing(self) -> list[str]:
        """Collect the generated text that must satisfy the public copy rules."""
        return [
            self.free_text,
            self.genre,
            self.target_region,
            *self.keywords,
            *self.languages,
            *self.actions.model_dump().values(),
        ]

    def in_chat_units(self) -> JsonObject:
        """Show the brief with money in euros and the reserve in percent, as chat edits use."""
        view = self.model_dump(mode="json", by_alias=True)
        view["budgetEur"] = hundredths(view.pop("budgetMinor"))
        view["reservePercent"] = hundredths(view.pop("reserveBps"))
        return view


def hundredths(value: int) -> int | float:
    """Divide by one hundred, keeping whole results as integers."""
    return value // 100 if value % 100 == 0 else value / 100


def merged(current: list[str], add: list[str], remove: list[str]) -> list[str]:
    """Drop removed items and append new ones, comparing case-insensitively."""
    dropped = {item.casefold() for item in remove}
    result = [item for item in current if item.casefold() not in dropped]
    known = {item.casefold() for item in result}
    for item in add:
        if item.casefold() not in known:
            known.add(item.casefold())
            result.append(item)
    return result


class CardChanges(BaseModel):
    """New recommendations for the cards the user asked to change."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    creators: Action | None = None
    plan: Action | None = None
    budget: Action | None = None
    video: Action | None = None
    marketing: Action | None = None

    @field_validator("*")
    @classmethod
    def actionable_text(cls, value: str | None) -> str | None:
        """Require an instruction on every changed card."""
        return None if value is None else actionable(value)


class BriefChanges(BaseModel):
    """Chat edits; omitted values keep the proposal, and lists change item by item."""

    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, extra="forbid", str_strip_whitespace=True
    )
    free_text: Action | None = None
    genre: Topic | None = None
    add_keywords: list[Topic] = Field(default_factory=list, max_length=8)
    remove_keywords: list[Topic] = Field(default_factory=list, max_length=8)
    add_languages: list[Topic] = Field(default_factory=list, max_length=5)
    remove_languages: list[Topic] = Field(default_factory=list, max_length=5)
    add_countries: list[str] = Field(default_factory=list, max_length=5)
    remove_countries: list[str] = Field(default_factory=list, max_length=5)
    target_region: str | None = Field(default=None, max_length=200)
    budget_eur: Euros | None = None
    reserve_percent: Percent | None = None
    start_date: str | None = Field(default=None, max_length=10)
    cards: CardChanges | None = None

    def apply(self, current: ReleaseBrief, message: str) -> ReleaseBrief:
        """Apply the edits to a copy of ``current`` and validate the entire result.

        Raises ValueError, including pydantic's ValidationError, for an invalid result.
        """
        fields = current.model_dump(mode="json")
        for name in ("free_text", "genre", "target_region", "start_date"):
            if (value := getattr(self, name)) is not None:
                fields[name] = value
        fields["keywords"] = merged(fields["keywords"], self.add_keywords, self.remove_keywords)
        fields["languages"] = merged(fields["languages"], self.add_languages, self.remove_languages)
        fields["target_countries"] = merged(
            fields["target_countries"],
            market_codes(self.add_countries),
            market_codes(self.remove_countries),
        )
        if self.budget_eur is not None:
            fields["budget_minor"] = self.budget_eur * 100
        # The model can emit a spurious reserve when only the total was mentioned.
        if self.reserve_percent is not None and RESERVE_MENTION.search(message):
            fields["reserve_bps"] = self.reserve_percent * 100
        if current.budget_minor != fields["budget_minor"]:
            # An earlier recommendation can quote the former total in cents.
            fields["actions"]["budget"] = re.sub(
                rf"(?<![\d.,]){current.budget_minor}\s+cents?\b",
                f"{fields['budget_minor']} cents",
                current.actions.budget,
                flags=re.I,
            )
        if self.cards is not None:
            fields["actions"].update(self.cards.model_dump(exclude_none=True))
        return ReleaseBrief.model_validate(fields)
