export interface PlanOptions {
  goal: "Discovery" | "Community" | "Followers" | "Release" | "Conversion";
  stage: "Starting out" | "Growing" | "Launching";
  format: "Flexible" | "On camera" | "Faceless" | "Voiceover" | "Animation";
  days: 7 | 14 | 30;
  postsPerWeek: number;
  minutesPerPost: number;
  resources: string;
  researchRunId: string | null;
  collaborations: boolean;
  startDate: string | null;
}

export type PostStatus = "Idea" | "Planned" | "Recorded" | "Published";

export interface PostEditInput {
  date: string;
  task: string;
  hook: string;
  alternateHook: string;
  shots: string[];
  caption: string;
  cta: string;
  hypothesis: string;
  status: PostStatus;
  locked: boolean;
  videoUrl: string | null;
}

export interface PostObservation {
  publishedAt: string;
  observedAt: string;
  views: string;
  likes: string | null;
  comments: string | null;
  shares: string | null;
}

export interface PlanLearning {
  direction: string;
  task: string;
  hook: string;
  metric: string;
  sampleSize: number;
  ageHours: number;
}

export interface PlanItem {
  dayOffset: number;
  date: string;
  creatorId: string | null;
  task: string;
  scriptId: string | null;
  direction: string | null;
  researchIdeaId: string | null;
  metric: string | null;
  status: PostStatus | null;
  locked: boolean | null;
  videoUrl: string | null;
  observation: PostObservation | null;
  evidenceIds: Array<string>;
}

export interface VideoScript {
  id: string;
  alternateHook: string | null;
  cta: string | null;
  hypothesis: string | null;
  hook: string;
  shots: Array<string>;
  caption: string;
  evidenceIds: Array<string>;
}

export interface CampaignResult {
  briefRevisionId: string;
  searchRunId: string | null;
  strategy: string;
  options: PlanOptions | null;
  revision: number | null;
  targetPosts: number | null;
  marketingUsed: boolean | null;
  learning: PlanLearning | null;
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
