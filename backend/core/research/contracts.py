"""Structured model output of idea research."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

MAX_IDEAS = 3
MAX_VIDEOS_PER_IDEA = 5

Alias = Annotated[str, StringConstraints(pattern=r"^V[0-9]{2}$")]


class ResearchIdeaCopy(BaseModel):
    """One generated idea citing sample videos by alias."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    title: str = Field(min_length=4, max_length=90)
    proposal: str = Field(min_length=10, max_length=350)
    hook: str = Field(min_length=3, max_length=120)
    video_ids: list[Alias] = Field(min_length=1, max_length=MAX_VIDEOS_PER_IDEA)

    @field_validator("video_ids")
    @classmethod
    def unique_ids(cls, value: list[str]) -> list[str]:
        """Reject repeated aliases."""
        if len(set(value)) != len(value):
            raise ValueError("video_ids must be unique")
        return value


class ResearchCopy(BaseModel):
    """The model class passed to the generation adapter."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    ideas: list[ResearchIdeaCopy] = Field(min_length=1, max_length=MAX_IDEAS)
