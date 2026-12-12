import type { DomainPartialError, Provenance } from "./common";
import type { VideoSnapshot } from "./videos";

export interface CreatorSnapshot {
  providerId: string;
  handle: string;
  displayName: string;
  bio: string;
  profileUrl: string;
  followerCount: string | null;
  avatarUrl: string | null;
  provenance: Provenance;
}

export interface CreatorMatch {
  creatorId: string;
  profile: CreatorSnapshot;
  videos: Array<VideoSnapshot>;
  videoProvenance: Provenance | null;
  contentFitScore: number;
  scoreVersion: string;
  scoreBreakdown: ContentScoreBreakdown;
  medianEr: number | null;
  medianViews: string | null;
  sampleSize: number;
  sampleFrom: string | null;
  sampleTo: string | null;
  warnings: Array<string>;
  audienceVerification: string;
  evidenceIds: Array<string>;
}

export interface SearchRun {
  id: string;
  query: string;
  briefRevisionId: string;
  briefVersion: number;
  status: string;
  createdAt: string;
  creditsCharged: number;
  matches: Array<CreatorMatch>;
  references: Array<VideoSnapshot>;
  partialErrors: DomainPartialError[];
  provenance: Provenance | null;
}

export interface CountryShare {
  countryCode: string;
  share: number;
}

export interface AudienceSnapshot {
  creatorId: string;
  countries: Array<CountryShare>;
  measurementWindow: string | null;
  coverage: string;
  completeness: string;
  verification: string;
  provenance: Provenance;
}

export interface ShortlistItem {
  creatorId: string;
  handle: string;
  rateMinor: number | null;
}

export interface Budget {
  currency: string;
  budgetMinor: number;
  reserveMinor: number;
  knownCostsMinor: number;
  remainingMinor: number;
  unknownRates: number;
  withinKnownBudget: boolean;
}

export interface ContentScoreBreakdown {
  keywordCoverage: number;
  matchedKeywords: string[];
  keywords: string[];
  erComponent: number;
  formula: string;
}
