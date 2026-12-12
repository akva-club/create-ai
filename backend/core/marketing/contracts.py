"""Bounded generation, user actions and public marketing contracts."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, model_validator
from pydantic.alias_generators import to_camel

from backend.core.common.validation import MAX_MONEY

type Copy = Annotated[str, StringConstraints(strip_whitespace=True, min_length=6, max_length=280)]
type Channel = Literal[
    "Playlist",
    "Press",
    "Community",
    "Social",
    "Radio",
    "Submissions",
    "Brand",
    "Sync",
    "Similar artists",
    "Trends",
    "Mentions",
]
type Stage = Literal["Saved", "Ready", "Contacted", "Replied", "Placed", "Declined"]
type Label = Annotated[str, StringConstraints(min_length=1, max_length=80)]
type Count = Annotated[int, Field(ge=0, le=2_147_483_647, strict=True)]
type Money = Annotated[int, Field(ge=0, le=MAX_MONEY, strict=True)]


class Contract(BaseModel):
    model_config = ConfigDict(
        extra="forbid", str_strip_whitespace=True, alias_generator=to_camel, populate_by_name=True
    )


class Segment(Contract):
    listeners: Copy
    motivation: Copy
    channel: str = Field(min_length=1, max_length=100)
    hook: Copy


class Strategy(Contract):
    positioning: Copy
    audiences: list[Segment] = Field(min_length=2, max_length=2)
    geography: Copy
    before: Copy
    launch: Copy
    follow_up: Copy
    participation: Copy
    grassroots: Copy
    conversion: Copy
    organic: Copy
    paid: Copy
    measurement: Copy
    press: Copy
    pitch: Copy
    ad: Copy
    caption: Copy
    cta: Copy


class Generate(Contract):
    action: Literal["generate"]


class Discover(Contract):
    action: Literal["discover"]
    target: str = Field(min_length=1, max_length=500)
    channel: Channel
    automatic: bool = Field(strict=True)
    key: UUID


class TrackPlacement(Contract):
    action: Literal["placement"]
    capture_id: UUID
    stage: Stage
    cost_minor: Money | None
    notes: str = Field(max_length=600)
    pitch: str = Field(max_length=2000)


class DailyResult(Contract):
    action: Literal["result"]
    day: date
    channel: Label
    spend_minor: Money
    impressions: Count | None
    reactions: Count | None
    shares: Count | None
    clicks: Count | None
    listeners: Count | None
    mentions: Count | None
    sound_uses: Count | None
    playlist_adds: Count | None

    @model_validator(mode="after")
    def observed(self) -> "DailyResult":
        """Distinguish a measured zero from an entirely unmeasured day."""
        if not self.spend_minor and all(
            value is None
            for value in self.model_dump(
                exclude={"action", "day", "channel", "spend_minor"}
            ).values()
        ):
            raise ValueError("Provide at least one observation.")
        return self


class Publish(Contract):
    action: Literal["publish"]
    channel: Label
    urls: list[Annotated[str, Field(min_length=1, max_length=2000)]] = Field(
        min_length=1, max_length=5
    )
    key: UUID


class Disable(Contract):
    action: Literal["disable"]
    page_id: UUID


type MarketingAction = Annotated[
    Generate | Discover | TrackPlacement | DailyResult | Publish | Disable,
    Field(discriminator="action"),
]
parse_action = TypeAdapter(MarketingAction)
