"""Register domain models with the existing core Django app and migration history."""

from backend.core.briefs.models import BriefRevision
from backend.core.browser.models import PageCapture
from backend.core.campaigns.models import CampaignRun
from backend.core.common.models import OperationLock, Record
from backend.core.creators.models import (
    BudgetRevision,
    Creator,
    DataSnapshot,
    SearchRun,
    ShortlistItem,
)
from backend.core.intake.models import Conversation, ConversationMessage
from backend.core.integrations.models import ApiCall
from backend.core.jobs.models import Job, JobCommand, JobEvent, Outbox
from backend.core.marketing.models import (
    ListeningDestination,
    ListeningPage,
    MarketingPlan,
    MarketingResult,
    MarketingSearch,
    MarketingTrend,
    Placement,
)
from backend.core.outreach.models import DraftRevision
from backend.core.projects.models import Project
from backend.core.research.models import IdeaResearchRun
from backend.core.uploads.models import Upload
from backend.core.videos.models import VideoJob, VideoRender, VideoTemplate

__all__ = [
    "ApiCall",
    "BriefRevision",
    "BudgetRevision",
    "CampaignRun",
    "Conversation",
    "ConversationMessage",
    "Creator",
    "DataSnapshot",
    "DraftRevision",
    "IdeaResearchRun",
    "Job",
    "JobCommand",
    "JobEvent",
    "ListeningDestination",
    "ListeningPage",
    "MarketingPlan",
    "MarketingResult",
    "MarketingSearch",
    "MarketingTrend",
    "Placement",
    "OperationLock",
    "Outbox",
    "PageCapture",
    "Project",
    "Record",
    "SearchRun",
    "ShortlistItem",
    "Upload",
    "VideoRender",
    "VideoTemplate",
    "VideoJob",
]
