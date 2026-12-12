import { useState, type FormEvent, type ReactNode } from 'react'
import { Pencil, X } from 'lucide-react'
import type { ConversationFact } from '../api/types'
import { errorText } from '../api/errors'
import { FACT_KEYS, FACT_LABELS } from './intake'

type FactKey = ConversationFact['key']
type FactValue = Pick<ConversationFact, 'key' | 'value'>

/** Facts kept for a conversation; the user edits, adds or removes them, and the server stores the result. */
export function ConversationFacts({ facts, disabled, onSave }: { facts: ConversationFact[]; disabled: boolean; onSave(facts: FactValue[]): Promise<void> }): ReactNode {
  const [editing, setEditing] = useState<FactKey | null>(null)
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const locked = disabled || busy
  const known = (key: FactKey) => facts.find((fact) => fact.key === key)
  const missing = FACT_KEYS.filter((key) => !known(key))

  /** Store every fact except `key`, plus `key` with `value` unless it is empty. */
  async function keep(key: FactKey, value: string): Promise<void> {
    setBusy(true)
    setError('')
    try {
      await onSave([...facts.filter((fact) => fact.key !== key).map((fact) => ({ key: fact.key, value: fact.value })), ...(value ? [{ key, value }] : [])])
      setEditing(null)
    } catch (failure: unknown) {
      setError(errorText(failure))
    } finally {
      setBusy(false)
    }
  }

  /** Save the edited value of the open fact. */
  function submit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault()
    if (editing && draft.trim()) void keep(editing, draft.trim())
  }

  return <details className="intake-source intake-facts">
    <summary>What I know · {facts.length}</summary>
    <dl>{FACT_KEYS.filter((key) => known(key) || editing === key).map((key) => {
      const fact = known(key)
      return <div key={key}>
        <dt>{FACT_LABELS[key]}</dt>
        {editing === key ? <dd><form className="fact-edit" onSubmit={submit}>
          <input value={draft} maxLength={120} autoFocus aria-label={FACT_LABELS[key]} onChange={(event) => setDraft(event.target.value)} />
          <button type="submit" className="btn-primary" disabled={locked || !draft.trim()}>Save</button>
          <button type="button" className="btn-ghost" disabled={busy} onClick={() => setEditing(null)}>Cancel</button>
        </form></dd> : fact && <dd>
          {fact.value}
          <span className="muted">{fact.edited ? ' · edited by you' : fact.quote ? ` · you said “${fact.quote}”` : ''}</span>
          <button type="button" className="btn-ghost fact-action" disabled={locked} aria-label={`Edit ${FACT_LABELS[key]}`} onClick={() => { setEditing(key); setDraft(fact.value) }}><Pencil size={13} /></button>
          <button type="button" className="btn-ghost fact-action" disabled={locked} aria-label={`Remove ${FACT_LABELS[key]}`} onClick={() => void keep(key, '')}><X size={13} /></button>
        </dd>}
      </div>
    })}</dl>
    {!facts.length && editing === null && <p className="muted">Nothing yet. Facts you state in the chat appear here.</p>}
    {missing.length > 0 && editing === null && <select value="" disabled={locked} aria-label="Add a fact" onChange={(event) => { setEditing(event.target.value as FactKey); setDraft('') }}>
      <option value="">Add a fact…</option>
      {missing.map((key) => <option key={key} value={key}>{FACT_LABELS[key]}</option>)}
    </select>}
    {error && <p role="alert" className="err">{error}</p>}
  </details>
}
