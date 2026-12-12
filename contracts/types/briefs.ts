export type Promotion = 'track' | 'blog' | 'news' | 'education' | 'other';

export interface BriefInput {
  freeText: string;
  genre: string;
  keywords: Array<string>;
  languages: Array<string>;
  targetCountries: Array<string>;
  targetRegion: string;
  budgetMinor: number;
  reserveBps: number;
  startDate: string;
}

/** Recommended actions are generated together with the proposed campaign. */
export interface BriefActions {
  creators: string;
  plan: string;
  budget: string;
  video: string;
  marketing: string;
}

export type BriefSection = keyof BriefActions;

export interface BudgetEstimate {
  postsPerMarket: number;
  postCapMinor: number;
  productionMinor: number;
  promotionMinor: number;
  /** Budget assumptions and uncertainty, 12 to 1,200 characters. */
  rationale: string;
}

export interface ReleaseBrief extends BriefInput {
  promotion?: Promotion;
  actions: BriefActions;
  estimate?: BudgetEstimate | null;
}

export interface BriefRevision extends BriefInput {
  promotion?: Promotion;
  id: string;
  version: number;
  createdAt: string;
  actions: BriefActions | null;
  estimate?: BudgetEstimate | null;
}
