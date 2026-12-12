import { useState, type ReactNode } from 'react'
import { euro } from '../../common/format'
import { Button } from '../../common/ui'
import { Amount } from './Fields'
import { forecast, optimize, type Evidence } from './forecast'
import { cost, maxMoney, redistribute, type Draft, type EditPlan, type Totals } from './planner'

interface Props {
  music: boolean
  draft: Draft
  totals: Totals
  evidence: Evidence
  edit(changes: Partial<Draft>): void
  editPlan: EditPlan
}

const count = (value: number | null): string => value == null ? '—' : value.toLocaleString('en-GB')

/** Compare a feasible mix with the current draft. Previewing a mix never changes a package. */
export function Simulator({ music, draft, totals, evidence, edit, editPlan }: Props): ReactNode {
  const { plan, packages, budgetMinor } = draft
  const [rangeMax] = useState(Math.min(maxMoney, Math.max(100000, budgetMinor * 2)))
  const rows = packages.filter(row => row.included)
  const scenarios = forecast(draft, evidence)
  const paid = plan.adCpmMinor ? Math.floor(totals.limits.ads * 1000 / plan.adCpmMinor) : null
  const best = optimize(packages, evidence, totals.limits.creators, 'Reach')
  const feasible = best?.filter(row => row.included) ?? []
  const reach = best && forecast({ ...draft, packages: best }, evidence)[1].views
  return <div className="bu-stack">
    <section className="bu-box">
      <div className="bu-line"><h2>What fits this budget?</h2><strong>{euro(budgetMinor)}</strong></div>
      <input type="range" min={0} step="0.01" value={budgetMinor / 100} max={Math.max(rangeMax, budgetMinor) / 100}
        aria-label="Scenario budget in euros" onChange={event => edit({ budgetMinor: Math.round(Number(event.target.value) * 100) })} />
      <div className="bu-line"><span>Creator allocation</span><strong>{euro(totals.limits.creators)}</strong></div>
      {best && reach !== null ? <div className="bu-advice">
        <p>Best reach at this limit · {feasible.length} creators · {feasible.reduce((n, r) => n + r.posts, 0)} videos · {count(reach)} median views · {euro(feasible.reduce((n, r) => n + (cost(r) ?? 0), 0))}</p>
        <Button disabled={best.every((row, i) => row.included === packages[i].included)} onClick={() => edit({ packages: best })}>Use this selection in draft</Button>
      </div> : <p>Add priced creators with saved video metrics to see the highest projected views within this limit.</p>}
      <div className="bu-line"><span>Ad allocation</span><strong>{euro(totals.limits.ads)}</strong></div>
      <div className="bu-fields">
        <Amount label="Paid CPM" optional positive value={plan.adCpmMinor} update={adCpmMinor => editPlan({ adCpmMinor })} />
        <div className="bu-field">Paid impressions<strong>{count(paid)}</strong></div>
        <Button disabled={!plan.ads} onClick={() => editPlan(redistribute(plan, 'ads', 0))}>Remove ad spend</Button>
      </div>
      <p>Paid impressions use your price per thousand impressions and the full ad allocation. Creator views are counted separately.</p>
    </section>
    {!!packages.length && <section className="bu-box">
      <div className="bu-line"><h2>Selected creator scenarios</h2>
        <span>{rows.length} selected · {rows.reduce((n, item) => n + item.posts, 0)} videos</span></div>
      {music && <>
        <div className="bu-fields">
          <Amount label="Views to sound uses" percent optional value={plan.soundBps} update={soundBps => editPlan({ soundBps })} />
          <Amount label="Views to streams" percent optional value={plan.streamBps} update={streamBps => editPlan({ streamBps })} />
        </div>
        <p>Use your own conversion rates from earlier campaigns. Blank fields leave results unknown.</p>
      </>}
      {scenarios[1].views === null && <p className="bu-warn">Select creators with saved video metrics to calculate combined views.</p>}
      <div className="bu-scenarios">{scenarios.map(s => <div key={s.label}>
        <span className="label">{s.label}</span>
        <strong>{count(s.views)} <small>views</small></strong>
        <dl>{[
          ['Engagements', count(s.engagements)], ['Creator CPM', euro(s.cpm)],
          ...(music ? [['Sound uses', count(s.soundUses)], ['Cost per use', euro(s.costPerUse)], ['Streams', count(s.streams)]] : []),
        ].map(([label, value]) => <div className="bu-line" key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
      </div>)}</div>
      <p>Each package repeats its creator’s recent video views for the selected number of posts. Quartiles need at least three measured videos each. Engagements use median engagement rates. CPM uses package costs per thousand views. Audiences may overlap.</p>
    </section>}
  </div>
}
