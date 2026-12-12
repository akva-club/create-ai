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

export interface TemplateSourceInput {
  language: string;
  searchRunId: string | null;
  referenceVideoId: string | null;
  researchRunId: string | null;
  ideaId: string | null;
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
  }[];
  caption: string;
  reference: VideoSnapshot | null;
  referenceSampleSize: number;
  referenceScope: string;
  inspiration: TemplateInspiration | null;
  assumptions: string[];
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
}
