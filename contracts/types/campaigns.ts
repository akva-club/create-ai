export interface PlanItem {
  dayOffset: number;
  date: string;
  creatorId: string | null;
  task: string;
  scriptId: string | null;
  evidenceIds: Array<string>;
}

export interface VideoScript {
  id: string;
  hook: string;
  shots: Array<string>;
  caption: string;
  evidenceIds: Array<string>;
}

export interface CampaignResult {
  briefRevisionId: string;
  searchRunId: string | null;
  strategy: string;
  planItems: Array<PlanItem>;
  videoScripts: Array<VideoScript>;
  invitationBody: string | null;
  invitationCreatorId: string | null;
  evidenceIds: Array<string>;
  assumptions: Array<string>;
  generationMode: string;
  generationError: string;
}

export interface CampaignRun {
  id: string;
  createdAt: string;
  status: string;
  model: string;
  error: string;
  result: CampaignResult | null;
}
