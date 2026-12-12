import type { ReactNode } from 'react'
import { Plus, Trash2 } from 'lucide-react'
import type { BudgetExpense } from '../../api/types'
import { Button, Stats } from '../../common/ui'
import { euro } from '../../common/format'
import { Amount, StatusField } from './Fields'
import { names, statuses, timeline, type EditPlan, type Draft, type Totals } from './planner'

interface Props {
  draft: Draft
  totals: Totals
  editPlan: EditPlan
  start: string
}

/** A release calendar for envelopes, including expenses with explicit days. */
export function Week({ start, draft, totals }: Omit<Props, 'editPlan'>): ReactNode {
  const days = timeline(start, draft, totals)
  return <section className="bu-box">
    <h2>Launch week</h2>
    <ol className="bu-week">{days.map((day, i) => <li key={day.date}>
      <time dateTime={day.date}>{new Date(day.date).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' })}</time>
      <strong>{euro(day.amount)}</strong>
      <span>{day.action}</span>
      <small>{day.details.join(' · ') || `Day ${i + 1}`}</small>
    </li>)}</ol>
    <p>Suggested spending schedule. Dated expenses and launch-week creator deadlines take priority. Remaining funds follow the release stages. Reserve stays separate.</p>
  </section>
}

/** Track non-creator costs once and roll them into the same ledger as creator packages. */
export function Expenses({ draft, totals, editPlan, start }: Props): ReactNode {
  const expenses = draft.plan.expenses
  const add = (): void => editPlan({ expenses: [...expenses, { title: '', category: 'production', amountMinor: 0, day: 1, status: 'Planned' }] })
  return <div className="bu-stack">
    <section className="bu-box">
      <div className="bu-line"><h2>Expense ledger</h2><Button icon={<Plus size={15} />} disabled={expenses.length >= 50} onClick={add}>Add expense</Button></div>
      <Stats className="bu-stats" items={statuses.map(status => [status, euro(totals.byStatus[status])])} />
      <p>Totals include selected creator packages. Change creator payments in Creators. Each expense has one status and counts once. No payments are sent.</p>
      {expenses.map((item, index) => {
        const change = (patch: Partial<BudgetExpense>): void => editPlan({ expenses: expenses.map((x, i) => i === index ? { ...x, ...patch } : x) })
        return <div className="bu-expense" key={index}>
          <label className="bu-field">Expense<input value={item.title} maxLength={80} placeholder="e.g. Studio hire" onChange={e => change({ title: e.target.value })} /></label>
          <label className="bu-field">Category<select aria-label="Category" value={item.category} onChange={e => change({ category: e.target.value as BudgetExpense['category'] })}>
            {(['production', 'ads', 'promo'] as const).map(key => <option key={key} value={key}>{names[key]}</option>)}
          </select></label>
          <Amount label="Cost" value={item.amountMinor} update={n => change({ amountMinor: n! })} />
          <label className="bu-field">Day<select aria-label="Day" value={item.day} onChange={e => change({ day: Number(e.target.value) })}>
            {[1, 2, 3, 4, 5, 6, 7].map(day => <option key={day}>{day}</option>)}
          </select></label>
          <StatusField status={item.status} update={status => change({ status })} />
          <Button aria-label={`Remove expense ${index + 1}`} onClick={() => editPlan({ expenses: expenses.filter((_, i) => i !== index) })}><Trash2 size={16} /></Button>
        </div>
      })}
    </section>
    <Week start={start} draft={draft} totals={totals} />
  </div>
}
