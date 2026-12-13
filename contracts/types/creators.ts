import type { DomainPartialError, Provenance } from "./common";
import type { VideoSnapshot } from "./videos";

export interface CreatorSnapshot {
  providerId: string;
  handle: string;
  displayName: string;
  bio: string;
  profileUrl: string;
  followerCount: string | null;
  followingCount: string | null;
  likeCount: string | null;
  verified: boolean | null;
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
  /** No video in the last 30 days on a video page that was read; listed after active creators. */
  inactive: boolean;
  matchedDirections: string[];
  sourceVideoId: string | null;
}

export interface ExcludedCreator {
  handle: string;
  reasons: string[];
}

export interface DiscoveryStats {
  videoCount: number;
  creatorCount: number;
  skippedCount: number;
  pageCount: number;
}

export interface CreatorFiltersInput {
  activeDays: number;
  minPosts: number;
  minFollowers: number;
  minViews: number;
  minErPercent: number;
  excludeSeen: boolean;
  expanded: boolean;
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
  excluded: ExcludedCreator[];
  discovery: DiscoveryStats | null;
  references: Array<VideoSnapshot>;
  partialErrors: DomainPartialError[];
  provenance: Provenance | null;
}

export type SearchStage = "SEARCH" | "ENRICH";

export interface SearchProgress {
  searchRunId: string;
  query: string;
  startedAt: string;
  stage: SearchStage;
  candidates: number;
  profiles: number;
  enriched: number;
  creditsCharged: number;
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

export type PaymentStatus = "Planned" | "Quoted" | "Committed" | "Paid";

export interface CreatorPackageInput {
  creatorId: string;
  rateMinor: number | null;
  quoteMinor: number | null;
  included: boolean;
  posts: number;
  deadline: string | null;
  paymentStatus: PaymentStatus;
}

export interface ShortlistItem extends CreatorPackageInput {
  handle: string;
}

export interface BudgetExpense {
  title: string;
  category: "ads" | "production" | "promo";
  day: number;
  amountMinor: number;
  status: PaymentStatus;
}

export interface BudgetPlan {
  creators: number;
  ads: number;
  production: number;
  promo: number;
  adCpmMinor: number | null;
  soundBps: number | null;
  streamBps: number | null;
  expenses: BudgetExpense[];
}

export interface BudgetEditInput {
  version: string;
  budgetMinor: number;
  reserveBps: number;
  plan: BudgetPlan;
  packages: CreatorPackageInput[];
}

export interface BudgetAdvice {
  strategy: "Organic first" | "Balanced" | "Paid push";
  reason: string;
  nextStep: string;
}

export interface Budget {
  version: string;
  plan: BudgetPlan | null;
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
  topicComponent?: number;
  activeWeeks?: number;
  reachComponent?: number;
  consistency?: number;
  contactSignal?: boolean;
  formula: string;
}
