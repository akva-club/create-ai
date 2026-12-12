"""Validated project creation input and persisted track identity."""

from typing import NotRequired, TypedDict


class TrackData(TypedDict):
    title: str
    artist: str
    tags: list[str]


class ProjectData(TrackData):
    sourceUrl: NotRequired[str | None]
    uploadId: NotRequired[str | None]
