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

export interface BriefRevision {
  id: string;
  version: number;
  createdAt: string;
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
