"""Bounded task input, source observations, and generated intake answers."""

from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel


class IntakeMessage(BaseModel):
    """One untrusted conversation message; system roles are never accepted."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class IntakeRequest(BaseModel):
    """A bounded conversation ending in the current user task."""

    model_config = ConfigDict(extra="forbid")
    messages: list[IntakeMessage] = Field(min_length=1, max_length=15)

    @model_validator(mode="after")
    def validate_conversation(self) -> "IntakeRequest":
        """Require alternating turns and a context that fits the local model window."""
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

    kind: Literal["track", "tiktok_profile"]
    provider: str
    url: str
    metadata_url: str | None = None
    handle: str | None = None


class SourceObservation(BaseModel):
    """Public facts from one real provider response; absent values remain unknown."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")
    kind: Literal["track", "tiktok_profile"]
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
    missing_fields: list[str] = Field(default_factory=list)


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


class IntakeResponse(TaskAnalysis):
    """One attributed answer and the facts actually available to its generator."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")
    model: str
    source: SourceObservation | None
