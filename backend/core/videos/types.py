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
