import { useRef, useState, type ReactNode } from 'react'
import { Check, SlidersHorizontal, Sparkles } from 'lucide-react'
import type { BudgetAdvice, Project } from '../../api/types'
import { getApiClient } from '../../api/client'
import { errorText } from '../../api/errors'
import { Button, ErrorText } from '../../common/ui'
import { euro } from '../../common/format'
import { Amount } from './Fields'
import { allocate, categories, cost, maxMoney, names, presets, redistribute, strategy, type EditPlan, type Split, type Draft, type Totals } from './planner'

const colors = { creators: '#ed7889', ads: '#f2c46b', production: '#80cfb3', promo: '#9abcf3' }
const benefits = [
  'Invest in creator posts and original footage. Skip paid ads.',
  'Compare creator posts with a small paid test.',
  'Back one proven cut. Leave less for new footage.',
]

/** Render both an accessible allocation list and its complementary chart. */
function Ring({ totals }: { totals: Totals }): ReactNode {
  const total = totals.available + totals.reserve
  let offset = 0
  const slices = total ? categories.map(key => {
    const start = offset
    offset += totals.limits[key]
    return `${colors[key]} ${start * 100 / total}% ${offset * 100 / total}%`
  }) : []
  const background = total ? `conic-gradient(${slices.join(',')}, #565750 0)` : 'var(--surface-2)'
  return <div className="bu-ring" style={{ background }} aria-hidden>
    <div><span className="label">After reserve</span><strong>{currency(totals.available)}</strong></div>
  </div>
}

const currency = (amount: number): string => '€' + (amount / 100).toLocaleString('en-GB', { maximumFractionDigits: 2 })

interface Props {
  project?: Project
  recommendation?: string
  draft: Draft
  totals: Totals
  edit(changes: Partial<Draft>): void
  editPlan: EditPlan
}

/** Preview total, reserve and alternative envelopes. No model calls until requested. */
export function Allocation({ project, recommendation, draft, totals, edit, editPlan }: Props): ReactNode {
  const { plan, budgetMinor, reserveBps } = draft
  const [advice, setAdvice] = useState<BudgetAdvice | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [rangeMax] = useState(Math.min(maxMoney, Math.max(100000, budgetMinor * 2)))
  const drag = useRef<Split | null>(null)
  const selected = strategy(plan)
  const setTotal = (next: number): void => edit({ budgetMinor: next })
  const ask = async (): Promise<void> => {
    if (!project?.budget) return
    setBusy(true)
    setError('')
    try {
      setAdvice(await getApiClient().recommendBudget(project.id, project.budget.version))
    } catch (reason) {
      setError(errorText(reason))
    } finally {
      setBusy(false)
    }
  }
  const large = draft.packages.find(item => item.included && (cost(item) ?? 0) > totals.limits.creators / 2)
  const handle = project?.shortlist.find(item => item.creatorId === large?.creatorId)?.handle
  return <div className="bu-stack">
    <div className="bu-controls">
      <Amount label="Campaign budget" value={budgetMinor} update={n => setTotal(n!)} />
      <div className="bu-range">
        <div className="bu-line"><span>What if…</span>
          <div className="bu-wrap">{[0, 10000].map(n => <button type="button" key={n} onClick={() => setTotal(n)}>{currency(n)}</button>)}
            <button type="button" disabled={budgetMinor > maxMoney / 2} onClick={() => setTotal(budgetMinor * 2)}>Double</button></div>
        </div>
        <input aria-label="Simulate campaign budget in euros" type="range" min={0} step="0.01"
          max={Math.max(rangeMax, budgetMinor) / 100} value={budgetMinor / 100} onChange={e => setTotal(Math.round(Number(e.target.value) * 100))} />
      </div>
      <Amount label="Reserve" value={reserveBps} percent update={n => edit({ reserveBps: n! })} />
    </div>
    <div className="bu-presets">
      {Object.entries(presets).map(([label, split], index) => {
        const limits = allocate(split, totals.available)
        return <button type="button" key={label} aria-pressed={selected === label} onClick={() => editPlan(split)}>
          <div className="bu-line"><strong>{label}</strong>{selected === label && <Check size={16} aria-hidden />}</div>
          <span>{benefits[index]}</span>
          <div className="bu-bar" aria-hidden>{categories.map(key => <i key={key} style={{ width: split[key] + '%', background: colors[key] }} />)}</div>
          <small>{currency(limits.creators)} creators · {currency(limits.ads)} ads</small>
        </button>
      })}
    </div>
    <section className="bu-box">
      <div className="bu-line"><h2><SlidersHorizontal size={17} /> Allocation</h2><span className="label">{selected}</span></div>
      <div className="bu-allocation">
        <Ring totals={totals} />
        <div>
          {categories.map(key => <div className="bu-split" key={key}>
            <span><i style={{ background: colors[key] }} />{names[key]}</span>
            <input type="range" min={0} max={100} value={plan[key]} aria-label={names[key] + ' share'} aria-valuetext={plan[key] + '%'}
              style={{ accentColor: colors[key] }} onPointerDown={() => { drag.current = plan }} onPointerUp={() => { drag.current = null }}
              onPointerCancel={() => { drag.current = null }} onBlur={() => { drag.current = null }}
              onChange={e => editPlan(redistribute(drag.current ?? plan, key, Number(e.target.value)))} />
            <small>{plan[key]}%</small><b className={totals.used[key] > totals.limits[key] ? 'bu-warn' : ''}>{currency(totals.limits[key])}</b>
          </div>)}
          <div className="bu-split"><span><i />Reserve</span><span /><small>{reserveBps / 100}%</small><b>{currency(totals.reserve)}</b></div>
          <p>Sliders divide the amount after reserve. Moving one adjusts the others.</p>
        </div>
      </div>
    </section>
    {totals.available <= 10000 && <section className="bu-box bu-organic">
      <h2>{totals.available ? 'Small budget' : 'No spend'} · Organic launch</h2>
      <p>Film two takes of the same hook on your phone. Ask a collaborator to duet the strongest one, then reply to a listener with a third clip.</p>
      <p>Allow about 30 minutes per clip. Confirm free collaborations at €0 and leave unknown rates blank.</p>
      {!!totals.available && <Button onClick={() => editPlan(presets['Organic first'])}>Remove ads and paid pages</Button>}
    </section>}
    <section className="bu-box">
      <div className="bu-line"><h2><Sparkles size={17} /> Budget advisor</h2>
        {project?.budget && project.budget.budgetMinor > project.budget.reserveMinor &&
          <Button busy={busy && 'Considering the saved brief…'} onClick={ask}>Ask AI about saved brief</Button>}
      </div>
      {recommendation && !project?.budget?.plan && <p>{recommendation}</p>}
      {handle && <p className="bu-warn">@{handle} takes more than half of the creator allocation. Compare a smaller package before committing.</p>}
      {totals.unknown > 0 && <p>With an even split, allow up to {euro(Math.floor(Math.max(0, totals.limits.creators - totals.used.creators) / totals.unknown))} per unpriced creator.</p>}
      {totals.limits.ads > 0 && <p>Keep the ad allocation open until you have compared your first two posts.</p>}
      {!handle && !totals.unknown && !totals.limits.ads && <p>Start with a hook you can film yourself. Compare two cuts before confirming creator packages.</p>}
      <ErrorText>{error}</ErrorText>
      {advice && <div className="bu-advice">
        <strong>{advice.strategy}</strong><p>{advice.reason} {advice.nextStep}</p>
        <Button onClick={() => editPlan(presets[advice.strategy])}>Preview suggestion</Button>
      </div>}
    </section>
  </div>
}
