"""Build a track proposal in short model steps so each call stays within one minute."""

from dataclasses import dataclass
from datetime import date
from typing import Literal

from django.core import signing
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from pydantic.alias_generators import to_camel

from backend.core.briefs.proposals import (
    Action,
    Countries,
    Keywords,
    Languages,
    Money,
    ReleaseBrief,
    Reserve,
    actionable,
    market_codes,
)
from backend.core.common.types import JsonObject
from backend.core.errors import DomainError
from backend.core.intake.contracts import IntakeMessage, IntakeResponse, SourceObservation

STEP_TIMEOUT_SECONDS = 60
DRAFT_SALT = "intake.brief-draft"
DRAFT_MAX_AGE_SECONDS = 3600
DRAFT_TASK = "track campaign proposal"

type StepName = Literal["market", "idea", "launch", "content"]


class DraftPart(BaseModel):
    """One generated piece of the proposal; field names match the final brief."""

    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, extra="forbid", str_strip_whitespace=True
    )

    def writing(self) -> list[str]:
        """Collect the generated text that must satisfy the public copy rules."""
        return [
            text
            for value in self.model_dump().values()
            for text in (value if isinstance(value, list) else [value])
            if isinstance(text, str)
        ]


class MarketPart(DraftPart):
    """Who the release is for and where to test it."""

    genre: str = Field(min_length=1, max_length=200)
    keywords: Keywords
    languages: Languages
    target_countries: Countries
    target_region: str = Field(default="", max_length=200)

    @field_validator("target_countries")
    @classmethod
    def country_codes(cls, values: list[str]) -> list[str]:
        """Accept only actual campaign markets."""
        return market_codes(values)

    def writing(self) -> list[str]:
        """Collect the written fields; country codes are checked by their own rule."""
        return [self.genre, self.target_region, *self.keywords, *self.languages]


class IdeaPart(DraftPart):
    """The visual idea and the pilot money."""

    free_text: Action
    budget_minor: Money
    reserve_bps: Reserve


class LaunchPart(DraftPart):
    """Card steps for creators, the posting plan and the budget."""

    creators: Action
    plan: Action
    budget: Action

    @field_validator("*")
    @classmethod
    def actionable_text(cls, value: str) -> str:
        """Require an instruction on every card."""
        return actionable(value)


class ContentPart(DraftPart):
    """Card steps for the video and marketing."""

    video: Action
    marketing: Action

    @field_validator("*")
    @classmethod
    def actionable_text(cls, value: str) -> str:
        """Require an instruction on every card."""
        return actionable(value)


@dataclass(frozen=True)
class DraftStep:
    """One model call: its output schema and the instruction appended to the shared context."""

    name: StepName
    output: type[DraftPart]
    instruction: str


ACTION_RULE = (
    "Each value is one distinct English sentence of 6-12 words starting with a verb. "
    "Describe what to fund, never repeat amounts or percentages. "
)

STEPS: tuple[DraftStep, ...] = (
    DraftStep(
        "market",
        MarketPart,
        "Write only the market part. genre: a short genre label. keywords: 3-5 TikTok "
        "search topics of 1-3 words about the sound, mood or scenes, not words of the "
        "title. languages: 1-2 English language names. "
        "targetCountries: 1-3 ISO alpha-2 test markets such as GB or US. targetRegion: "
        "an empty string or a region of under 4 words. ",
    ),
    DraftStep(
        "idea",
        IdeaPart,
        "Write only the idea part. freeText: one visual idea based on the title, one "
        "sentence under 20 words. budgetMinor: a pilot budget in EUR cents "
        "(400 EUR = 40000). reserveBps: a reserve in basis points (10% = 1000). ",
    ),
    DraftStep(
        "launch",
        LaunchPart,
        "Write only these card steps. creators: which creators fit and why. plan: the "
        "sequence of solo videos. budget: how to spend the funded posts. " + ACTION_RULE,
    ),
    DraftStep(
        "content",
        ContentPart,
        "Write only these card steps. video: the opening shot of the first clip. "
        "marketing: one channel test with a metric. " + ACTION_RULE,
    ),
)


class BriefDraft(BaseModel):
    """A signed, partly generated proposal: the observed track and the finished steps."""

    model_config = ConfigDict(extra="forbid")
    source: SourceObservation
    messages: list[IntakeMessage] = Field(min_length=1, max_length=15)
    today: date
    parts: dict[StepName, JsonObject] = Field(default_factory=dict)
    model: str | None = None

    def next_step(self) -> DraftStep | None:
        """Return the first step without a result, or None when the proposal is complete."""
        return next((step for step in STEPS if step.name not in self.parts), None)

    def context(self, step: DraftStep, instructions: str) -> JsonObject:
        """Share one prompt prefix across steps; the step's instruction comes last."""
        context: JsonObject = {
            "today": self.today.isoformat(),
            "source": track_facts(self.source),
        }
        if len(self.messages) > 1 or self.messages[0].content != self.source.url:
            context["messages"] = [message.model_dump() for message in self.messages]
        if self.parts:
            context["draft"] = {name: self.prompt_part(name) for name in self.parts}
        context["instructions"] = instructions + step.instruction
        return context

    def prompt_part(self, name: StepName) -> JsonObject:
        """Show a finished part to the model; money is given in whole euros, not cents."""
        part = dict(self.parts[name])
        minor = part.pop("budgetMinor", None)
        if isinstance(minor, int):
            part["budgetEur"] = minor // 100
        return part

    def brief(self) -> ReleaseBrief:
        """Assemble the complete proposal; the source genre, when known, wins."""
        market, idea = self.parts["market"], self.parts["idea"]
        fields = {
            **market,
            **idea,
            "startDate": self.today.isoformat(),
            "actions": {**self.parts["launch"], **self.parts["content"]},
        }
        if self.source.genre:
            if len(self.source.genre) > 200:
                raise DomainError("SCHEMA_CHANGED", "The source genre exceeds the supported size.")
            fields["genre"] = self.source.genre
        try:
            return ReleaseBrief.model_validate(fields)
        except ValidationError as error:
            raise DomainError(
                "LLM_UNAVAILABLE", "The model did not return a usable proposal."
            ) from error

    def token(self) -> str:
        """Sign the draft so the next step continues it without inspecting the track again."""
        token = signing.dumps(self.model_dump(mode="json"), salt=DRAFT_SALT, compress=True)
        if len(token) > 32768:
            raise DomainError("SCHEMA_CHANGED", "The brief draft exceeds the supported size.")
        return token

    @classmethod
    def restore(cls, token: str) -> "BriefDraft":
        """Read a signed draft issued within the last hour."""
        try:
            return cls.model_validate(
                signing.loads(token, salt=DRAFT_SALT, max_age=DRAFT_MAX_AGE_SECONDS)
            )
        except (signing.BadSignature, ValidationError) as error:
            raise DomainError(
                "VALIDATION_ERROR", "The brief draft is invalid or expired; send the link again."
            ) from error


def track_facts(source: SourceObservation) -> JsonObject:
    """Keep recording evidence in the prompt and leave transport metadata out."""
    return source.model_dump(
        mode="json",
        by_alias=True,
        include={
            "title",
            "provider",
            "artist",
            "artist_role",
            "genre",
            "album",
            "description",
            "duration_ms",
            "release_date",
        },
    )


class DraftRequest(BaseModel):
    """Start a draft from a link, or continue a signed draft by one step."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")
    messages: list[IntakeMessage] | None = Field(default=None, min_length=1, max_length=15)
    allow_paid_sources: bool = Field(default=False, strict=True)
    draft_token: str | None = Field(default=None, min_length=1, max_length=32768)

    @model_validator(mode="after")
    def one_start(self) -> "DraftRequest":
        """Require exactly one of a new conversation or a draft to continue."""
        if (self.messages is None) == (self.draft_token is None):
            raise ValueError("Send either messages or a draft token.")
        if self.messages is not None and (
            len(self.messages) % 2 == 0
            or any(
                message.role != ("user" if index % 2 == 0 else "assistant")
                for index, message in enumerate(self.messages)
            )
            or sum(len(message.content) for message in self.messages) > 8000
        ):
            raise ValueError("Conversation must alternate and end with the user message.")
        return self


class DraftView(BaseModel):
    """The public state of a draft: finished parts and the step that runs next."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")
    token: str
    source: SourceObservation
    steps: list[StepName]
    parts: dict[StepName, JsonObject]
    next: StepName

    @classmethod
    def of(cls, draft: BriefDraft) -> "DraftView":
        """Describe an unfinished draft."""
        step = draft.next_step()
        if step is None:
            raise DomainError("VALIDATION_ERROR", "A finished draft has no next step.")
        return cls(
            token=draft.token(),
            source=draft.source,
            steps=[item.name for item in STEPS],
            parts=draft.parts,
            next=step.name,
        )


class DraftResponse(BaseModel):
    """Either the draft to continue or the finished answer, never both."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")
    draft: DraftView | None = None
    result: IntakeResponse | None = None
