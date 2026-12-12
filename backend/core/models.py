"""Register domain models with the existing core Django app and migration history."""

from backend.core.briefs.models import BriefRevision
from backend.core.campaigns.models import CampaignRun
from backend.core.common.models import OperationLock, Record
from backend.core.creators.models import Creator, DataSnapshot, SearchRun, ShortlistItem
from backend.core.integrations.models import ApiCall
from backend.core.outreach.models import DraftRevision
from backend.core.projects.models import Project
from backend.core.research.models import IdeaResearchRun
from backend.core.uploads.models import Upload
from backend.core.videos.models import VideoRender, VideoTemplate

__all__ = [
    "ApiCall",
    "BriefRevision",
    "CampaignRun",
    "Creator",
    "DataSnapshot",
    "DraftRevision",
    "IdeaResearchRun",
    "OperationLock",
    "Project",
    "Record",
    "SearchRun",
    "ShortlistItem",
    "Upload",
    "VideoRender",
    "VideoTemplate",
]
