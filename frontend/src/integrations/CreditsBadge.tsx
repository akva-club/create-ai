import type { ProviderQuota } from '../api/types'

/** Exact count up to five digits, then thousands rounded down so the circle never overstates: 123456 → 123k. */
function short(n: number): string {
  return n < 100_000 ? String(n) : `${Math.floor(n / 1000)}k`
}

/** Circle with the provider credits left, from the server ledger; a dash while unknown. */
export default function CreditsBadge({ quota, live }: { quota: ProviderQuota | null; live?: boolean }) {
  const left = quota?.creditsRemaining ?? null
  const title =
    quota == null
      ? 'Provider credits: unknown'
      : `Provider credits left: ${left ?? 'unknown until a balance check'}; spendable now: ${quota.availableToSpend}` +
        (quota.unresolvedCalls ? `; ${quota.unresolvedCalls} calls unresolved` : '')
  return (
    <div className="credits-badge" data-live={live || undefined} title={title} role="status" aria-label={title}>
      <b>{left == null ? '—' : short(left)}</b>
      <span>credits</span>
    </div>
  )
}
