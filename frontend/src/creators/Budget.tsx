import { useState } from 'react'
import { getApiClient } from '../api/client'
import type { Project, ShortlistItem } from '../api/types'
import { hundredths } from './rates'
import { euro } from '../common/format'
import { errorText } from '../api/errors'
import { Badge, Empty, Button, Section, Stats } from '../common/ui'

/** Shortlisted creator rates and the server budget summary. React recomputes nothing itself; it shows Project.budget. */
export default function Budget({ project, reload }: { project: Project; reload(): Promise<void> }) {
  const b = project.budget
  if (!project.brief || !b) return <Empty title="A brief comes first">The budget and reserve come from the brief.</Empty>
  return (
    <div className="cr">
      <Stats
        className="bu-sum"
        label="Budget summary"
        items={[
          [project.brief.actions ? 'Proposed budget' : 'Budget', euro(b.budgetMinor)],
          [`Reserve (${project.brief.reserveBps / 100}%)`, euro(b.reserveMinor)],
          ['Known rates', euro(b.knownCostsMinor)],
          ['Remaining', <span className={b.remainingMinor < 0 ? 'bu-neg' : undefined}>{euro(b.remainingMinor)}</span>],
          ['Unknown rates', b.unknownRates],
        ]}
      />
      <p>
        {b.withinKnownBudget ? <Badge tone="ok">Within the known budget</Badge> : <Badge tone="err">Over budget</Badge>}{' '}
        {b.unknownRates > 0 && <span className="cr-small">Remaining ignores {b.unknownRates === 1 ? 'one creator' : `${b.unknownRates} creators`} without a rate.</span>}
      </p>

      {project.brief.actions?.budget && <Section title="Proposed allocation"><p>{project.brief.actions.budget}</p></Section>}
      <Section title="Optional creator costs" className="">
        <p className="cr-small">EUR per creator. Leave empty when the rate is unknown; 0 means free.</p>
        {project.shortlist.length === 0 ? (
          <Empty title="No creators on the shortlist">The brief budget is ready to use. Saved creator rates can refine the estimate when available.</Empty>
        ) : (
          <ul className="bu-rows">
            {project.shortlist.map((x) => (
              <Rate key={`${x.creatorId}:${x.rateMinor}`} projectId={project.id} item={x} reload={reload} />
            ))}
          </ul>
        )}
      </Section>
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
      await getApiClient().setCreatorRate(projectId, item.creatorId, minor)
    } catch (e) {
      setError(errorText(e))
      setBusy(false)
      return
    }
    // A new rate remounts the row (key); the same one only clears busy.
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
      <Button variant="primary" busy={busy && 'Saving…'} disabled={invalid || text === saved} onClick={save}>
        Save
      </Button>
      {(invalid || error) && (
        <p className="err bu-err" role="alert">
          {invalid ? 'A number in EUR, max 2 decimals.' : error}
        </p>
      )}
    </li>
  )
}
