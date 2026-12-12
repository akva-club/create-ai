import { useState, type ReactNode } from 'react'
import type { PaymentStatus } from '../../api/types'
import { hundredths } from '../rates'
import { maxMoney, statuses } from './planner'

interface AmountProps {
  label: string
  value: number | null
  update(value: number | null): void
  optional?: boolean
  percent?: boolean
  positive?: boolean
}

/** Keep decimal keystrokes intact. Invalid text remains visible and blocks the entire form. */
export function Amount({ label, value, update, optional, percent, positive }: AmountProps): ReactNode {
  const [editing, setEditing] = useState<{ text: string; last: number | null } | null>(null)
  const text = editing && editing.last === value ? editing.text : value === null ? '' : String(value / 100)
  const parse = (input: string): number | null => {
    const n = hundredths(input)
    return n === null || n > (percent ? 10000 : maxMoney) || (positive && !n) ? null : n
  }
  const invalid = !(optional && !text.trim()) && parse(text) === null
  return <label className="bu-field">
    <span>{label}</span>
    <span className="bu-number"><em>{percent ? '%' : '€'}</em>
      <input inputMode="decimal" aria-label={label} aria-invalid={invalid} value={text} maxLength={14}
        placeholder={optional ? 'Unknown' : '0'} onBlur={() => { if (!invalid) setEditing(null) }}
        onChange={event => {
          const raw = event.target.value
          const amount = parse(raw)
          const valid = amount !== null || (optional && !raw.trim())
          setEditing({ text: raw, last: valid ? amount : value })
          if (valid) update(amount)
        }} />
    </span>
    {invalid && <small>Enter {percent ? '0–100%' : positive ? '€0.01–1,000,000' : '€0–1,000,000'} with up to two decimals.</small>}
  </label>
}

/** Status belongs to one package or one expense. */
export function StatusField({ status, update }: { status: PaymentStatus; update(next: PaymentStatus): void }): ReactNode {
  return <label className="bu-field">Status
    <select aria-label="Status" value={status} onChange={e => update(e.target.value as PaymentStatus)}>
      {statuses.map(label => <option key={label}>{label}</option>)}
    </select>
  </label>
}
