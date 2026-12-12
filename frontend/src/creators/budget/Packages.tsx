import { useState, type ReactNode } from 'react'
import { Badge, Button, Empty, Stats } from '../../common/ui'
import { compact, euro, pct } from '../../common/format'
import type { CreatorPackageInput, Project } from '../../api/types'
import { confirmed, cost, type Draft, type Totals } from './planner'
import { optimize, viewsFor, type Evidence, type Goal } from './forecast'
import { Amount, StatusField } from './Fields'

interface Props {
  project: Project
  draft: Draft
  totals: Totals
  evidence: Evidence
  update(rows: CreatorPackageInput[]): void
}

/** Compare package-level prices, preserving all candidates when a subset is selected. */
export function Packages({ project, draft, totals, evidence, update }: Props): ReactNode {
  const [feedback, setFeedback] = useState('')
  const [smallOnly, setSmallOnly] = useState(false)
  const rows = draft.packages
  if (!rows.length) return <Empty title="No creators shortlisted">Star up to three candidates in Creators to compare rates, packages and recent posts.</Empty>
  const cap = totals.limits.creators
  const select = (goal: Goal): void => {
    const picked = optimize(rows, evidence, cap, goal, smallOnly)
    if (picked) update(picked)
    setFeedback(picked ? `${goal} · ${picked.filter(item => item.included).length} selected for this draft.`
      : 'No eligible package fits. Check rates and allocation. Audience fit also needs a saved estimate for your target countries.')
  }
  return <div className="bu-stack">
    <section className="bu-box">
      <div className="bu-line"><h2>Creator selection</h2><strong>{euro(totals.used.creators)} of {euro(cap)}</strong></div>
      <p>Choose by projected views, summed content fit, average reported share in your target countries or views per euro. Committed and paid creators stay included. Unpriced offers are skipped.</p>
      <label className="bu-wrap"><input type="checkbox" checked={smallOnly} onChange={event => {
        setSmallOnly(event.target.checked)
        setFeedback('')
      }} /> Only consider accounts under 100K followers for new picks</label>
      <div className="bu-wrap">{(['Reach', 'Content fit', 'Audience fit', 'Value'] as const).map(goal =>
        <Button key={goal} onClick={() => select(goal)}>Best {goal.toLowerCase()}</Button>)}</div>
      {feedback && <span role="status">{feedback}</span>}
    </section>
    {rows.map((row, i) => {
      const match = evidence.get(row.creatorId)
      const views = viewsFor(match, row)
      const price = cost(row)
      const room = cap - totals.used.creators + (row.included ? price ?? 0 : 0)
      const change = (patch: Partial<CreatorPackageInput>): void => {
        setFeedback('')
        update(rows.map((other, j) => j === i ? { ...row, ...patch } : other))
      }
      return <section className="bu-box" key={row.creatorId} aria-label={'Package for ' + project.shortlist[i].handle}>
        <div className="bu-line">
          <label className="bu-include"><input type="checkbox" checked={row.included} disabled={confirmed(row.paymentStatus)}
            onChange={e => change({ included: e.target.checked })} />@{project.shortlist[i].handle}</label>
          <Badge tone={row.included ? 'ok' : 'muted'}>{row.included ? 'Included' : 'Comparison only'}</Badge>
        </div>
        <Stats className="bu-stats" items={[
          ['Median views', compact(match?.medianViews ?? null)], ['Content fit', match ? match.contentFitScore + '/100' : '—'],
          ['Target audience', pct(match?.targetShare ?? null)],
          ['Package CPM', views && price !== null ? euro(Math.round(price * 1000 / views)) : '—'],
          ['Offer ceiling', euro(Math.max(0, room))],
        ]} />
        <div className="bu-fields">
          <Amount label="Quote" optional value={row.quoteMinor} update={quoteMinor => change({ quoteMinor })} />
          <Amount label="Agreed rate" optional value={row.rateMinor} update={rateMinor => change({ rateMinor })} />
          <label className="bu-field">Videos<input type="number" min={1} max={100} value={row.posts || ''} onChange={e => change({ posts: Number(e.target.value) })} /></label>
          <label className="bu-field">Deadline<input type="date" value={row.deadline ?? ''} onChange={e => change({ deadline: e.target.value || null })} /></label>
          <StatusField status={row.paymentStatus} update={paymentStatus => change({ paymentStatus, included: confirmed(paymentStatus) || row.included })} />
        </div>
        {price !== null && price > room && room >= 0 && <p className="bu-warn">A reduction of {euro(price - room)} would fit this package.</p>}
        {!match && <p>No active match for this brief. Prices still count when included.</p>}
      </section>
    })}
    <p>Enter the price for the whole package. The agreed rate replaces the quote. Blank means unknown and €0 means free. A ceiling assumes all other known choices stay fixed.</p>
  </div>
}
