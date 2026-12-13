"""Integer monetary values shared by validation and public serialization."""

from datetime import date
from typing import Annotated, Literal, Self, TypedDict
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator
from pydantic.alias_generators import to_camel

from backend.core.briefs.proposals import Money, Reserve


class BudgetData(TypedDict):
    currency: str
    budgetMinor: int
    reserveMinor: int
    knownCostsMinor: int
    remainingMinor: int
    unknownRates: int
    withinKnownBudget: bool


type ExpenseCategory = Literal["ads", "production", "promo"]
type Status = Literal["Planned", "Quoted", "Committed", "Paid"]
type Share = Annotated[int, Field(strict=True, ge=0, le=100)]


class BudgetFields(BaseModel):
    model_config = ConfigDict(
        extra="forbid", alias_generator=to_camel, populate_by_name=True, str_strip_whitespace=True
    )


class Expense(BudgetFields):
    title: str = Field(min_length=1, max_length=80)
    category: ExpenseCategory
    day: int = Field(strict=True, ge=1, le=7)
    amount_minor: Money
    status: Status


class Split(BudgetFields):
    """Percentages of the post-reserve pool for the four spending categories."""

    creators: Share
    ads: Share
    production: Share
    promo: Share

    @model_validator(mode="after")
    def full_split(self) -> Self:
        """Require the four shares to cover the whole pool."""
        if self.creators + self.ads + self.production + self.promo != 100:
            raise ValueError("Allocate exactly one hundred percent.")
        return self


class Allocation(Split):
    """A split with its expenses and optional simulation assumptions."""

    expenses: list[Expense] = Field(max_length=50)
    ad_cpm_minor: Money | None
    sound_bps: Reserve | None
    stream_bps: Reserve | None

    @model_validator(mode="after")
    def positive_cpm(self) -> Self:
        """Require a positive price for a paid impression estimate."""
        if self.ad_cpm_minor == 0:
            raise ValueError("CPM must be positive.")
        return self

    def limits(self, available: int) -> dict[str, int]:
        """Round cumulative boundaries so the four categories conserve every cent."""
        result, offset = {}, 0
        for key in ("creators", "ads", "production", "promo"):
            end = offset + getattr(self, key)
            result[key] = available * end // 100 - available * offset // 100
            offset = end
        return result


class CreatorPackage(BudgetFields):
    creator_id: UUID
    included: StrictBool
    quote_minor: Money | None
    rate_minor: Money | None
    deadline: date | None
    posts: int = Field(strict=True, ge=1, le=100)
    payment_status: Status

    @field_validator("deadline", mode="before")
    @classmethod
    def calendar_day(cls, value: object) -> date | None:
        """Accept only a calendar date, never a timestamp coerced to midnight."""
        if value is None or type(value) is date:
            return value
        if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
            raise ValueError("Use a calendar date for the deadline.")
        return date.fromisoformat(value)

    @model_validator(mode="after")
    def validate_agreement(self) -> Self:
        """Do not hide an obligation or mistake an unknown payable amount for zero."""
        if self.payment_status in {"Committed", "Paid"} and (
            self.rate_minor is None or not self.included
        ):
            raise ValueError("A confirmed package needs a rate and must stay included.")
        if self.payment_status == "Quoted" and self.quote_minor is None:
            raise ValueError("A quoted package needs a quote.")
        return self


class BudgetEdit(BudgetFields):
    version: str = Field(min_length=1, max_length=64)
    budget_minor: Money
    reserve_bps: Reserve
    plan: Allocation
    packages: list[CreatorPackage] = Field(max_length=3)
