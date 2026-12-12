export interface ProviderQuota {
  creditsCharged: number;
  creditsCommitted: number;
  creditsRemaining: number | null;
  spendLimit: number;
  creditReserve: number;
  availableToSpend: number;
  unresolvedCalls: number;
}
