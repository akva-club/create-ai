import type { DomainPartialError, Provenance } from "./common";
import type { VideoSnapshot } from "./videos";

export interface IdeaResearchRun {
  id: string;
  createdAt: string;
  finishedAt: string | null;
  briefRevisionId: string;
  briefVersion: number;
  queries: Array<string>;
  days: number;
  language: string;
  status: string;
  generationMode: string;
  model: string;
  error: string;
  creditsCharged: number;
  /** Null while the run is RUNNING or after it FAILED: no sample was saved. */
  data: ResearchData | null;
}

export interface IdeaResearchPlan {
  queries: string[];
  maxQueries: number;
  estimatedCredits: number;
  maxVideos: number;
  availableToSpend: number;
}

export interface ResearchVideo extends VideoSnapshot {
  provenance: Provenance;
  matchedQueries: string[];
  evidenceIds: string[];
  evidenceAlias: string;
  ageDays: number;
  researchScore: number;
  erView: number | null;
  scoreBreakdown: {
    keywordCoverage: number;
    matchedKeywords: string[];
    freshness: number;
    relativeLogViews: number;
    formula: string;
  };
}

export interface ResearchIdea {
  id: string;
  title: string;
  proposal: string;
  hook: string;
  score: number;
  scoreVersion: "idea-v1";
  referenceVideos: ResearchVideo[];
  evidenceIds: string[];
  sampleSize: number;
  knownCreatorCount: number;
  medianEr: number | null;
  validErSampleSize: number;
  warnings: string[];
}

export interface ResearchData {
  ideas: ResearchIdea[];
  videos: ResearchVideo[];
  stats: {
    returnedRecords: number;
    duplicateRecords: number;
    excludedUnknownDate: number;
    excludedOutsideWindow: number;
    eligibleUniqueVideos: number;
    sampleSize: number;
    llmSampleSize: number;
    knownCreatorCount: number;
    unknownCreatorCount: number;
  };
  queryResults: {
    query: string;
    status: string;
    returnedCount: number;
    provenance: Provenance | null;
  }[];
  partialErrors: DomainPartialError[];
  windowStart: string;
  windowEnd: string;
  sourceTimeFilter: "this-week" | "this-month";
  scoreFormula: string;
  scope: "QUERY_SAMPLE" | "SAVED_DATA";
  assumptions: string[];
  llmOutputValidated: boolean;
  parentResearchRunId: string | null;
}
