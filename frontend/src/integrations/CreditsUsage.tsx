import { useEffect } from 'react'
import { refreshQuota, useQuota, useQuotaError } from './quota'

const compactFormat = new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 })

/** Short credit count for the sidebar, e.g. 3508 → "3.5k", 1000000000 → "1b". */
const compact = (value: number): string => compactFormat.format(value).toLowerCase()

/** Provider credits at the bottom of the sidebar, from the server ledger; a dash while unknown. */
export default function CreditsUsage() {
  const quota = useQuota()
  const error = useQuotaError()
  useEffect(() => void refreshQuota(), [])
  const left = quota?.creditsRemaining ?? null
  const title =
    error ? error.detail : quota == null
      ? 'Provider credits: unknown'
      : `Provider credits left: ${left ?? 'unknown until a balance check'}; spendable now: ${quota.availableToSpend}` +
        `; spent ${quota.creditsCharged} of ${quota.spendLimit}` +
        (quota.unresolvedCalls ? `; ${quota.unresolvedCalls} calls unresolved` : '')
  const spent = quota && quota.spendLimit > 0 ? Math.min(100, Math.round((quota.creditsCharged / quota.spendLimit) * 100)) : 0
  return (
    <section className="side-usage" aria-label="Provider credits" title={title}>
      <p className="side-h">Credits</p>
      <div className="usage-row">
        <div className="usage-top">
          <span>Left</span>
          {quota ? <b role="status">{left == null ? '—' : compact(left)}</b> : error ? <span role="status">Unavailable</span> : <span className="skeleton usage-skeleton" role="status" aria-label="Loading credits" />}
        </div>
        {quota && (
          <div className="usage-top">
            <span>Spent</span>
            <b>{spent === 0 && quota.creditsCharged > 0 ? '<1' : spent}%</b>
          </div>
        )}
        <div className="usage-bar" role="progressbar" aria-label="Credits spent of the limit" aria-valuenow={spent} aria-valuemin={0} aria-valuemax={100}>
          <i style={{ width: `${spent}%` }} />
        </div>
      </div>
    </section>
  )
}
