import type { BriefRevision } from "./briefs";
import type { CampaignRun } from "./campaigns";
import type { AudienceSnapshot, Budget, SearchRun, ShortlistItem } from "./creators";
import type { DraftRevision } from "./outreach";
import type { IdeaResearchRun } from "./research";
import type { VideoJob, VideoRender, VideoTemplate } from "./videos";

export interface CreateProjectInput {
  title: string;
  artist: string;
  tags: Array<string>;
  sourceUrl: string | null;
  uploadId: string | null;
}

export interface Project {
  id: string;
  title: string;
  artist: string;
  sourceUrl: string | null;
  uploadId: string | null;
  filename: string | null;
  duration: number | null;
  tags: Array<string>;
  createdAt: string;
  brief: BriefRevision | null;
  briefs: Array<BriefRevision>;
  shortlist: Array<ShortlistItem>;
  searches: Array<SearchRun>;
  audiences: Array<AudienceSnapshot>;
  campaigns: Array<CampaignRun>;
  drafts: Array<DraftRevision>;
  budget: Budget | null;
  videoTemplates: Array<VideoTemplate>;
  videoRenders: Array<VideoRender>;
  videoJobs: Array<VideoJob>;
  ideaResearchRuns: Array<IdeaResearchRun>;
}

export interface ProjectHistory {
  briefs: BriefRevision[];
  searches: SearchRun[];
  campaigns: CampaignRun[];
  drafts: DraftRevision[];
  audiences: AudienceSnapshot[];
  ideaResearchRuns: IdeaResearchRun[];
  videoTemplates: VideoTemplate[];
  videoRenders: VideoRender[];
  videoJobs: VideoJob[];
}
