import strawberry
from strawberry.scalars import JSON


@strawberry.type
class IdeaResearchRun:
    id: strawberry.ID
    created_at: str
    finished_at: str | None
    brief_revision_id: str
    brief_version: int
    queries: list[str]
    days: int
    language: str
    status: str
    generation_mode: str
    model: str
    error: str
    credits_charged: int
    data: JSON | None


@strawberry.type
class IdeaResearchPlan:
    queries: list[str]
    max_queries: int
    estimated_credits: int
    max_videos: int
    available_to_spend: int
