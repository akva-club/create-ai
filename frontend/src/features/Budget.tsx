import { useState } from 'react'
import { getProjectApi } from '../api/client'
import type { Project, ShortlistItem } from '../api/types'
import { hundredths } from '../lib/brief'
import { euro } from '../lib/format'
import { errorText } from '../api/errors'
import { Badge, Empty } from '../ui'

/** Shortlisted creator rates and the server's budget summary; the UI shows Project.budget and computes nothing itself. */
export default function Budget({ project, reload }: { project: Project; reload(): Promise<void> }) {
  const b = project.budget
  if (!project.brief || !b) return <Empty title="A brief comes first">The budget and reserve come from the brief.</Empty>
  return (
    <div className="cr">
      <dl className="bu-sum" aria-label="Budget summary">
        <div>
          <dt>Budget</dt>
          <dd>{euro(b.budgetMinor)}</dd>
        </div>
        <div>
          <dt>Reserve ({project.brief.reserveBps / 100}%)</dt>
          <dd>{euro(b.reserveMinor)}</dd>
        </div>
        <div>
          <dt>Known rates</dt>
          <dd>{euro(b.knownCostsMinor)}</dd>
        </div>
        <div>
          <dt>Remaining</dt>
          <dd className={b.remainingMinor < 0 ? 'bu-neg' : undefined}>{euro(b.remainingMinor)}</dd>
        </div>
        <div>
          <dt>Unknown rates</dt>
          <dd>{b.unknownRates}</dd>
        </div>
      </dl>
      <p>
        {b.withinKnownBudget ? <Badge tone="ok">Within the known budget</Badge> : <Badge tone="err">Over budget</Badge>}{' '}
        {b.unknownRates > 0 && <span className="cr-small">Remaining ignores {b.unknownRates === 1 ? 'one creator' : `${b.unknownRates} creators`} without a rate.</span>}
      </p>

      <section aria-label="Creator rates">
        <h2 className="dr-h">Rates</h2>
        <p className="cr-small">EUR per creator. Leave empty when the rate is unknown; 0 means free.</p>
        {project.shortlist.length === 0 ? (
          <Empty title="No creators on the shortlist">Add creators in the Creators section.</Empty>
        ) : (
          <ul className="bu-rows">
            {project.shortlist.map((x) => (
              <Rate key={`${x.creatorId}:${x.rateMinor}`} projectId={project.id} item={x} reload={reload} />
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}

function Rate({ projectId, item, reload }: { projectId: string; item: ShortlistItem; reload(): Promise<void> }) {
  const saved = item.rateMinor == null ? '' : (item.rateMinor / 100).toFixed(2)
  const [text, setText] = useState(saved)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const minor = text.trim() ? hundredths(text) : null
  const invalid = !!text.trim() && minor == null

  const save = async () => {
    if (busy || invalid) return
    setBusy(true)
    setError(null)
    try {
      await getProjectApi().setCreatorRate(projectId, item.creatorId, minor)
    } catch (e) {
      setError(errorText(e))
      setBusy(false)
      return
    }
    // A new rate remounts the row (key); an unchanged rate only clears busy.
    await reload()
    setBusy(false)
  }

  return (
    <li className="bu-row">
      <label htmlFor={`rate-${item.creatorId}`}>@{item.handle}</label>
      <input
        id={`rate-${item.creatorId}`}
        inputMode="decimal"
        value={text}
        placeholder="Unknown"
        aria-invalid={invalid || !!error}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => e.key === 'Enter' && save()}
      />
      <span className="cr-small">{item.rateMinor == null ? 'unknown' : euro(item.rateMinor)}</span>
      <button type="button" className="btn-primary cr-btn" disabled={busy || invalid || text === saved} onClick={save}>
        {busy ? 'Saving…' : 'Save'}
      </button>
      {(invalid || error) && (
        <p className="err bu-err" role="alert">
          {invalid ? 'A number in EUR, max 2 decimals.' : error}
        </p>
      )}
    </li>
  )
}
