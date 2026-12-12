"""Structured recommendations for a release and optional changes requested in chat."""

import re
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from pydantic.alias_generators import to_camel

from backend.core.briefs.countries import valid_country_code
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


class BriefChanges(BaseModel):
    """Only explicit chat edits; unspecified values leave the proposal intact."""

    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, extra="forbid", str_strip_whitespace=True
    )
    free_text: Action | None = None
    genre: Topic | None = None
    keywords: Keywords | None = None
    languages: Languages | None = None
    target_countries: Countries | None = None
    target_region: str | None = Field(default=None, max_length=200)
    budget_minor: Money | None = None
    reserve_bps: Reserve | None = None
    start_date: str | None = Field(default=None, max_length=10)
    action: Action | None = None

    def apply(self, current: ReleaseBrief, section: Section | None, message: str) -> ReleaseBrief:
        """Update supplied fields and only the active card, then validate the entire result."""
        fields = current.model_dump(mode="json")
        edits = self.model_dump(exclude_none=True, exclude={"action"})
        # The model can emit a spurious reserveBps when only the total was mentioned.
        if self.reserve_bps is not None and not re.search(
            r"%|\b(?:reserve|buffer|contingency|bps|percent|basis points)\b", message, re.I
        ):
            edits.pop("reserve_bps")
        fields.update(edits)
        if current.budget_minor != fields["budget_minor"]:
            # An earlier recommendation can quote the former total in cents.
            fields["actions"]["budget"] = re.sub(
                rf"(?<![\d.,]){current.budget_minor}\s+cents?\b",
                f"{fields['budget_minor']} cents",
                current.actions.budget,
                flags=re.I,
            )
        if self.action is not None:
            if section is None:
                raise ValueError("A card action requires an active section.")
            fields["actions"][section] = self.action
        return ReleaseBrief.model_validate(fields)
