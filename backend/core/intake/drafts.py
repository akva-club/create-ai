"""Build a campaign proposal in short model steps so each call stays within one minute."""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from django.core import signing
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from pydantic.alias_generators import to_camel

from backend.core.briefs.promotion import Promotion
from backend.core.briefs.proposals import (
    Action,
    BudgetEstimate,
    BudgetRationale,
    Countries,
    Euros,
    Keywords,
    Languages,
    ReleaseBrief,
    actionable,
    hundredths,
    market_codes,
)
from backend.core.common.types import JsonObject
from backend.core.common.validation import MAX_MONEY
from backend.core.errors import DomainError
from backend.core.intake.artist_research import ArtistSearch
from backend.core.intake.contracts import IntakeMessage, IntakeResponse, SourceObservation

STEP_TIMEOUT_SECONDS = 60
DRAFT_SALT = "intake.brief-draft"
DRAFT_MAX_AGE_SECONDS = 3600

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
    """Propose campaign scope and spending caps in whole euros for server calculation."""

    free_text: Action
    posts_per_market: int = Field(strict=True, ge=0, le=100)
    post_cap_eur: Euros
    production_eur: Euros
    promotion_eur: Euros
    reserve_percent: int = Field(strict=True, ge=0, le=99)
    rationale: BudgetRationale

    def proposal(self, markets: int) -> JsonObject:
        """Calculate cents once, rejecting inconsistent or oversized model assumptions."""
        estimate = BudgetEstimate(
            posts_per_market=self.posts_per_market,
            post_cap_minor=self.post_cap_eur * 100,
            production_minor=self.production_eur * 100,
            promotion_minor=self.promotion_eur * 100,
            rationale=self.rationale,
        )
        reserve = self.reserve_percent * 100
        try:
            total = estimate.total(markets, reserve)
        except ValueError as error:
            raise DomainError(
                "LLM_UNAVAILABLE", "The model proposed inconsistent costs."
            ) from error
        if total > MAX_MONEY:
            raise DomainError("LLM_UNAVAILABLE", "The model exceeded the campaign budget limit.")
        return {
            "freeText": self.free_text,
            "budgetMinor": total,
            "reserveBps": reserve,
            "estimate": estimate.model_dump(mode="json", by_alias=True),
        }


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
    "Write one concrete sentence per card in everyday language, under 22 words. Name the "
    "audience and what to test. Respect the post count. Omit prices and percentages. "
)

STEPS: tuple[DraftStep, ...] = (
    DraftStep(
        "market",
        MarketPart,
        "Use the supplied genre when present. Otherwise give a short, evidence-based "
        "topic in genre. Pick 3-5 TikTok search phrases for this niche, audience and "
        "creator formats. Choose 1-2 language names in English and "
        "1-3 distinct ISO alpha-2 test markets suited to this audience. Use targetRegion "
        "only when it adds information beyond the countries.",
    ),
    DraftStep(
        "idea",
        IdeaPart,
        "Write the first post in freeText. Give a specific opening and a reason to take "
        "the next action in at most two short, plain sentences. "
        "Size the campaign for the evidence and the user's constraints. For an established "
        "creator or act with documented demand, consider multiple formats per market and a "
        "wider rollout. With uncertain demand start small or organic. Fame alone is not "
        "a budget. Propose postsPerMarket (sponsored solo clips per selected country), "
        "postCapEur (spending ceiling per clip), productionEur and promotionEur (campaign "
        "totals for production and Spark Ads) in whole euros, plus a whole reservePercent "
        "for uncertainty. Use zero "
        "posts and zero cap together for organic only. These are assumptions, never quotes. "
        "Keep rationale to two short sentences, at most 40 words total. Explain which "
        "audience or topic signal supports the test scope and what remains uncertain. "
        "Do not repeat prices.",
    ),
    DraftStep(
        "launch",
        LaunchPart,
        "Creators: identify a specific creator niche and an observable selection criterion. "
        "Plan: sequence distinct solo formats and time a comparison. Budget: say what "
        "result should unlock further spending or stop the test. " + ACTION_RULE,
    ),
    DraftStep(
        "content",
        ContentPart,
        "Video: direct the first seconds, a cut and payoff without restating the concept. "
        "Marketing: compare two hooks on one channel with a metric and decision rule. "
        + ACTION_RULE,
    ),
)


class BriefDraft(BaseModel):
    """A signed, partly generated proposal: the observed source and the finished steps."""

    model_config = ConfigDict(extra="forbid")
    source: SourceObservation
    promotion: Promotion | None
    messages: list[IntakeMessage] = Field(min_length=1, max_length=15)
    today: date
    owner_id: int | None = None
    research: ArtistSearch | None = None
    # An uploaded file starts with its project, so the song is transcribed meanwhile.
    project_id: UUID | None = None
    lyrics_since: datetime | None = None
    lyric_line: str | None = Field(default=None, max_length=200)
    lyrics: str | None = Field(default=None, max_length=1600)
    parts: dict[StepName, JsonObject] = Field(default_factory=dict)
    model: str | None = None

    def next_step(self) -> DraftStep | None:
        """Return the first step without a result, or None when the proposal is complete."""
        return next((step for step in STEPS if step.name not in self.parts), None)

    def context(self, step: DraftStep, instructions: str) -> JsonObject:
        """Share one prompt prefix across steps; the step's instruction comes last."""
        context: JsonObject = {
            "today": self.today.isoformat(),
            "source": source_facts(self.source),
            "promotion": self.promotion,
        }
        if len(self.messages) > 1 or self.messages[0].content != self.source.url:
            context["messages"] = [message.model_dump() for message in self.messages]
        if self.parts:
            context["draft"] = {name: self.prompt_part(name) for name in self.parts}
        context["instructions"] = instructions + step.instruction
        return context

    def prompt_part(self, name: StepName) -> JsonObject:
        """Show finished parts in euros without losing fractional reserve rounding."""
        part = dict(self.parts[name])
        minor = part.pop("budgetMinor", None)
        if isinstance(minor, int):
            part["budgetEur"] = hundredths(minor)
            part["reservePercent"] = hundredths(part.pop("reserveBps"))
            if part.get("estimate"):
                part["estimate"] = BudgetEstimate.model_validate(part["estimate"]).in_euros()
        return part

    def record(self, step: DraftStep, result: DraftPart, model: str) -> None:
        """Normalize verified metadata and computed costs before showing any step."""
        part = result.model_dump(mode="json", by_alias=True)
        if isinstance(result, MarketPart):
            part["targetCountries"] = list(dict.fromkeys(result.target_countries))
            if self.source.genre:
                part["genre"] = self.source.genre
        if isinstance(result, IdeaPart):
            part = result.proposal(len(self.parts["market"]["targetCountries"]))
        self.parts[step.name] = part
        self.model = model

    def brief(self) -> ReleaseBrief:
        """Assemble the normalized parts into a validated release proposal."""
        market, idea = self.parts["market"], self.parts["idea"]
        fields = {
            "promotion": self.promotion,
            **market,
            **idea,
            "startDate": self.today.isoformat(),
            "actions": {**self.parts["launch"], **self.parts["content"]},
        }
        try:
            return ReleaseBrief.model_validate(fields)
        except ValidationError as error:
            raise DomainError(
                "LLM_UNAVAILABLE", "The model did not return a usable proposal."
            ) from error

    def token(self) -> str:
        """Sign the draft so the next step continues it without inspecting the source again."""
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


def source_facts(source: SourceObservation) -> JsonObject:
    """Pass only evidence relevant to the subject of the promotion."""
    if source.kind != "track":
        return source.model_dump(
            mode="json",
            by_alias=True,
            exclude_none=True,
            include={
                "kind",
                "provider",
                "title",
                "handle",
                "artist",
                "artist_role",
                "description",
                "bio",
                "follower_count",
                "retrieved_at",
            },
        )
    facts = source.model_dump(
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
            "lyrics_summary",
        },
    )
    if source.artist_sources:
        facts["artistSources"] = [
            {
                "site": urlsplit(page.url).hostname,
                "title": page.title[:160],
                "observedAt": page.observed_at,
                "excerpt": page.excerpt,
            }
            for page in source.artist_sources
        ]
    return facts


class DraftRequest(BaseModel):
    """Start a draft from a link or an uploaded song, or continue a signed draft by one step."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")
    messages: list[IntakeMessage] | None = Field(default=None, min_length=1, max_length=15)
    upload_id: UUID | None = None
    allow_paid_sources: bool = Field(default=False, strict=True)
    draft_token: str | None = Field(default=None, min_length=1, max_length=32768)
    promotion: Promotion | None = None
    research_action: Literal["retry", "skip"] | None = None

    @model_validator(mode="after")
    def one_start(self) -> "DraftRequest":
        """Require exactly one of a new conversation, an upload or a draft to continue."""
        starts = (self.messages, self.upload_id, self.draft_token)
        if sum(start is not None for start in starts) != 1:
            raise ValueError("Send messages, an upload or a draft token.")
        if self.promotion and (not self.draft_token or self.research_action):
            raise ValueError("Choose a format only for an undecided draft.")
        if self.research_action and not self.draft_token:
            raise ValueError("Research controls require a draft.")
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
    research: ArtistSearch | None
    waiting: Literal["lyrics"] | None
    source: SourceObservation
    promotion: Promotion | None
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
            promotion=draft.promotion,
            research=draft.research,
            waiting="lyrics" if draft.lyrics_since else None,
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
