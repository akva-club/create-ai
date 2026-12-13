import type { Provenance } from "./common";

export interface VideoSnapshot {
  providerVideoId: string;
  creatorId: string | null;
  url: string;
  coverUrl: string | null;
  caption: string;
  publishedAt: string | null;
  views: string | null;
  likes: string | null;
  comments: string | null;
  shares: string | null;
  provenance: Provenance | null;
}

export interface VideoTemplate {
  id: string;
  createdAt: string;
  briefRevisionId: string;
  generationMode: string;
  model: string;
  error: string;
  data: VideoTemplateData;
}

export interface VideoRender {
  id: string;
  templateId: string;
  createdAt: string;
  status: string;
  config: VideoRenderConfig;
  error: string;
  filename: string;
  uploadId: string;
  audioDuration: number | null;
  fileUrl: string | null;
}

export interface ReferenceOptions {
  videos: VideoSnapshot[];
  sampleSize: number;
  rankedSampleSize: number;
  rankingMetric: "VIEWS";
  scope: "SAVED_SEARCH_SAMPLE";
  searchRunId: string | null;
}

export interface CampaignPostSourceInput {
  runId: string;
  revision: number;
  scriptId: string;
}

export interface TemplateSourceInput {
  language: string;
  searchRunId: string | null;
  referenceVideoId: string | null;
  researchRunId: string | null;
  ideaId: string | null;
  campaignPost?: CampaignPostSourceInput | null;
}

export interface TemplateInspiration {
  researchRunId: string;
  ideaId: string;
  title: string;
  proposal: string;
  hook: string;
  evidenceIds: string[];
  days: number;
  generationMode: string;
}

export interface VideoTemplateData {
  name: string;
  durationSeconds: 15;
  width: 1080;
  height: 1920;
  language: "uk" | "en" | "ro";
  scenes: {
    startSecond: number;
    endSecond: number;
    text: string;
    direction: string;
    /** Absent in templates created before scene clips. */
    visualPrompt?: string;
  }[];
  caption: string;
  reference: VideoSnapshot | null;
  referenceSampleSize: number;
  referenceScope: string;
  inspiration: TemplateInspiration | null;
  campaignPost?: CampaignPostSourceInput & { date: string; task: string };
  assumptions: string[];
  /** The song and start the scene texts were matched to; absent until then. */
  audio?: { uploadId: string; startSeconds: number };
}

export interface VideoRenderConfig {
  texts: string[];
  palette: "mint" | "violet" | "sunset";
  startSeconds: number;
  durationSeconds: 15;
  width: 1080;
  height: 1920;
  fps: 24;
  trackTitle: string;
  artist: string;
  /** Scene clips used as the background; absent or empty for the palette background. */
  clipIds?: string[];
}

export interface VideoJob {
  id: string;
  createdAt: string;
  kind: "SOUNDTRACK" | "LYRICS" | "CLIP";
  templateId: string | null;
  scene: number | null;
  prompt: string;
  status: "QUEUED" | "RUNNING" | "READY" | "FAILED";
  error: string;
  model: string;
  finishedAt: string | null;
  fileUrl: string | null;
  uploadId: string | null;
  filename: string | null;
  audioDuration: number | null;
  /** Where the chorus (loudest 15 seconds) of a transcribed song begins; set on ready lyrics jobs. */
  startSeconds: number | null;
  /** Transcribed lines of a ready lyrics job; empty otherwise. */
  lyrics: LyricLine[];
}

export interface LyricLine {
  start: number;
  end: number;
  text: string;
}
