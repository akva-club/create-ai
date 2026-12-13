import strawberry

from backend.core.briefs.types import BriefRevision
from backend.core.campaigns.types import CampaignRun
from backend.core.creators.types import AudienceSnapshot, Budget, SearchRun, ShortlistItem
from backend.core.outreach.types import DraftRevision
from backend.core.research.types import IdeaResearchRun
from backend.core.videos.types import VideoJob, VideoRender, VideoTemplate


@strawberry.input
class CreateProjectInput:
    title: str
    artist: str
    tags: list[str]
    source_url: str | None = None
    upload_id: strawberry.ID | None = None


@strawberry.type
class Project:
    id: strawberry.ID
    title: str
    artist: str
    source_url: str | None
    upload_id: str | None
    filename: str | None
    duration: float | None
    tags: list[str]
    created_at: str
    brief: BriefRevision | None
    briefs: list[BriefRevision]
    shortlist: list[ShortlistItem]
    searches: list[SearchRun]
    audiences: list[AudienceSnapshot]
    campaigns: list[CampaignRun]
    drafts: list[DraftRevision]
    budget: Budget | None
    video_templates: list[VideoTemplate]
    video_renders: list[VideoRender]
    video_jobs: list[VideoJob]
    idea_research_runs: list[IdeaResearchRun]
