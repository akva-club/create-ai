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

export interface ReleaseBrief extends BriefInput {
  actions: BriefActions;
}

export interface BriefRevision extends BriefInput {
  id: string;
  version: number;
  createdAt: string;
  actions: BriefActions | null;
}
