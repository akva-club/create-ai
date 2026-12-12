export interface Provenance {
  provider: string;
  endpoint: string;
  sourceUrl: string;
  retrievedAt: string;
  providerObservedAt: string | null;
  snapshotId: string;
  isCached: boolean;
  isStale: boolean;
  missingFields: Array<string>;
}

export interface DomainPartialError {
  code: string;
  message: string;
  handle?: string;
  query?: string;
}
