import strawberry
from strawberry.scalars import JSON

from backend.core.api.types import Provenance


@strawberry.type
class VideoSnapshot:
    provider_video_id: str
    creator_id: str | None
    url: str
    cover_url: str | None
    caption: str
    published_at: str | None
    views: str | None
    likes: str | None
    comments: str | None
    shares: str | None
    provenance: Provenance | None


@strawberry.type
class VideoTemplate:
    id: strawberry.ID
    created_at: str
    brief_revision_id: str
    generation_mode: str
    model: str
    error: str
    data: JSON


@strawberry.type
class VideoRender:
    id: strawberry.ID
    template_id: str
    created_at: str
    status: str
    config: JSON
    error: str
    filename: str
    upload_id: str
    audio_duration: float | None
    file_url: str | None


@strawberry.type
class LyricLine:
    start: float
    end: float
    text: str


@strawberry.type
class VideoJob:
    id: strawberry.ID
    created_at: str
    kind: str
    template_id: str | None
    scene: int | None
    prompt: str
    status: str
    error: str
    model: str
    finished_at: str | None
    file_url: str | None
    upload_id: str | None
    filename: str | None
    audio_duration: float | None
    start_seconds: float | None
    lyrics: list[LyricLine]


@strawberry.type
class ReferenceOptions:
    videos: list[VideoSnapshot]
    sample_size: int
    ranked_sample_size: int
    ranking_metric: str
    scope: str
    search_run_id: str | None


@strawberry.input
class CampaignPostSourceInput:
    run_id: strawberry.ID
    revision: int
    script_id: str


@strawberry.input
class TemplateSourceInput:
    language: str
    search_run_id: strawberry.ID | None = None
    reference_video_id: str | None = None
    research_run_id: strawberry.ID | None = None
    idea_id: str | None = None
    campaign_post: CampaignPostSourceInput | None = None
