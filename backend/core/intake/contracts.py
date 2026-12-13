"""Bounded task input, source observations, and generated intake answers."""

from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel

from backend.core.briefs.proposals import BriefChanges, ReleaseBrief, Section
from backend.core.creators.contracts import Split


class IntakeMessage(BaseModel):
    """One untrusted conversation message; system roles are never accepted."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class IntakeRequest(BaseModel):
    """A bounded conversation ending in the current user task."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")
    messages: list[IntakeMessage] = Field(min_length=1, max_length=15)
    source_token: str | None = Field(default=None, min_length=1, max_length=32768)
    section: Section | None = None
    allow_paid_sources: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def validate_conversation(self) -> "IntakeRequest":
        """Require alternating turns and a context that fits the local model window."""
        if self.section is not None and not self.source_token:
            raise ValueError("Select a section of an existing brief.")
        if len(self.messages) % 2 == 0 or any(
            message.role != ("user" if index % 2 == 0 else "assistant")
            for index, message in enumerate(self.messages)
        ):
            raise ValueError("Conversation must alternate user and assistant and end with user.")
        if sum(len(message.content) for message in self.messages) > 8000:
            raise ValueError("Conversation exceeds 8000 characters; start a new task.")
        return self


@dataclass(frozen=True)
class SourceTarget:
    """A validated public URL and fixed metadata endpoint selected by application code."""

    kind: Literal["track", "video", "tiktok_profile"]
    provider: str
    url: str
    metadata_url: str | None = None
    handle: str | None = None
    resource: Literal["track", "video", "sound", "profile"] = "track"
    resource_id: str | None = None


class ArtistSource(BaseModel):
    """A dated excerpt from an inspected original page, separate from provider metadata."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")
    title: str = Field(max_length=500)
    url: str = Field(max_length=2000, pattern=r"^https://")
    observed_at: str
    excerpt: str = Field(min_length=1, max_length=800)


class SourceObservation(BaseModel):
    """Public provider facts and separate artist references. Unknown fields stay unknown."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")
    kind: Literal["track", "video", "tiktok_profile"]
    provider: str
    url: str
    retrieved_at: str
    title: str | None = None
    artist: str | None = None
    cover_url: str | None = None
    album: str | None = None
    genre: str | None = None
    duration_ms: int | None = None
    release_date: str | None = None
    handle: str | None = None
    provider_id: str | None = None
    bio: str | None = None
    follower_count: str | None = None
    artist_role: Literal["performer", "uploader", "unknown"] = "unknown"
    description: str | None = None
    track_id: str | None = None
    missing_fields: list[str] = Field(default_factory=list)
    artist_sources: list[ArtistSource] = Field(default_factory=list, max_length=3)
    # Inferred by the model from transcribed lyrics when nothing identified the recording.
    lyrics_summary: str | None = Field(default=None, max_length=400)


class SourceReader(Protocol):
    """Inspect an explicit source without inventing fields or creating a project."""

    def inspect(self, target: SourceTarget) -> SourceObservation:
        """Fetch bounded source data or raise an explicit domain error."""
        ...


class TaskAnalysis(BaseModel):
    """The model's bounded interpretation and next helpful response."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    task: Literal["release_planning", "creator_analysis", "clarification"]
    reply: str = Field(min_length=1, max_length=1800)


FACT_KEYS = ("goal", "niche", "region", "available_time", "budget")
type FactKey = Literal["goal", "niche", "region", "available_time", "budget"]


class FactProposal(BaseModel):
    """One user fact the model read from the conversation, with the user's exact words."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    key: FactKey
    value: str = Field(min_length=1, max_length=120)
    quote: str = Field(min_length=2, max_length=300)


class TurnAnalysis(TaskAnalysis):
    """The model's answer plus the facts it read from the user's messages."""

    facts: list[FactProposal] = Field(default_factory=list, max_length=5)


class BriefDiscussion(BaseModel):
    """An answer to a release message; changes and split apply only when ``intent`` is edit.

    Fields are generated in order, so the model decides and writes the edit before the
    reply that describes it. ``split`` is the new budget allocation of an account release.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    intent: Literal["answer", "edit", "clarify"]
    changes: BriefChanges | None
    split: Split | None = None
    reply: str = Field(min_length=1, max_length=1800)
    facts: list[FactProposal] = Field(default_factory=list, max_length=5)
    task: Literal["release_planning"] = "release_planning"


class ReleaseContext(BaseModel):
    """A verified source, its current proposal and the most recent generated reply."""

    model_config = ConfigDict(extra="forbid")
    source: SourceObservation
    brief: ReleaseBrief
    model: str
    reply: str


class IntakeResponse(TaskAnalysis):
    """The attributed answer, proposed actions, and actual saved project identity if owned."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")
    model: str
    source: SourceObservation | None
    source_token: str | None = None
    brief: ReleaseBrief | None = None
    project_id: str | None = None
    revision_id: str | None = None
    conversation_id: str | None = None


class ConversationHistory(BaseModel):
    """Complete earlier turns imported into a new account conversation."""

    model_config = ConfigDict(extra="forbid")
    messages: list[IntakeMessage] = Field(default_factory=list, max_length=40)
    source_token: str | None = Field(
        default=None, alias="sourceToken", max_length=32768, min_length=1
    )

    @model_validator(mode="after")
    def validate_history(self) -> "ConversationHistory":
        """Require complete alternating turns that start with the user."""
        if len(self.messages) % 2 or any(
            message.role != ("user" if index % 2 == 0 else "assistant")
            for index, message in enumerate(self.messages)
        ):
            raise ValueError("History must alternate user and assistant and end with assistant.")
        return self


class TurnRequest(BaseModel):
    """The next user message of an account conversation."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    content: str = Field(min_length=1, max_length=2000)
    section: Section | None = None
    revision_id: str | None = Field(default=None, alias="revisionId", max_length=36, min_length=1)
    allow_paid_sources: bool = Field(default=False, alias="allowPaidSources", strict=True)


class FactEdit(BaseModel):
    """A fact value written by the user."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    key: FactKey
    value: str = Field(min_length=1, max_length=120)


class FactsUpdate(BaseModel):
    """The complete set of facts the user keeps; omitted facts are removed."""

    model_config = ConfigDict(extra="forbid")
    facts: list[FactEdit] = Field(max_length=len(FACT_KEYS))

    @model_validator(mode="after")
    def validate_keys(self) -> "FactsUpdate":
        """Reject a fact listed twice."""
        if len({fact.key for fact in self.facts}) != len(self.facts):
            raise ValueError("Each fact may be listed once.")
        return self


class StoredFact(BaseModel):
    """A fact as kept on a conversation; a null value records a removal.

    ``position`` is the index of the message that grounds the fact, or of the last
    message when the user edited it. Only a later message may replace it.
    """

    model_config = ConfigDict(extra="forbid")
    value: str | None
    quote: str | None
    position: int = Field(ge=-1)
    edited: bool
