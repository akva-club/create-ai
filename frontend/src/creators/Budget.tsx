import { useMemo, useRef, useState, type ReactNode } from 'react'
import { Check, RotateCcw } from 'lucide-react'
import { getApiClient } from '../api/client'
import { DomainError, errorText } from '../api/errors'
import type { BriefRevision, Project, ReleaseBrief } from '../api/types'
import { isMusic } from '../briefs/promotion'
import { euro } from '../common/format'
import { Empty, Button, ErrorText } from '../common/ui'
import { Allocation } from './budget/Allocation'
import { Expenses } from './budget/Expenses'
import { Packages } from './budget/Packages'
import { Simulator } from './budget/Simulator'
import { evidenceFor } from './budget/forecast'
import { draftFor, summarize, type Draft, type EditPlan } from './budget/planner'

interface Props {
  project: Project
  reload(): Promise<void>
  accept(project: Project): void
}

const tabs = ['Overview', 'Creators', 'Simulator', 'Expenses'] as const
type Tab = typeof tabs[number]
const tabNames: Record<Tab, string> = {
  Overview: 'My budget', Creators: 'Creator fees', Simulator: 'Compare options', Expenses: 'Expenses',
}

/** Keep the board on its persisted version until one complete, server-validated edit succeeds. */
export default function Budget(props: Props): ReactNode {
  const { project } = props
  if (!project.brief || !project.budget) return <Empty title="A brief comes first">Save the project brief to start budgeting.</Empty>
  return <Planner key={project.budget.version} brief={project.brief} saved={props} />
}

/** One draft across all tabs. Reset discards only this local preview. */
export function Planner({ brief, saved }: { brief: ReleaseBrief | BriefRevision; saved?: Props }): ReactNode {
  const project = saved?.project
  const [initial] = useState(() => draftFor(brief, project))
  const [draft, setDraft] = useState(initial)
  const [tab, setTab] = useState<Tab>('Overview')
  const [reset, setReset] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [stale, setStale] = useState(false)
  const container = useRef<HTMLFieldSetElement>(null)
  const totals = summarize(draft)
  const evidence = useMemo(() => project ? evidenceFor(project) : new Map(), [project])
  const edited = JSON.stringify(draft) !== JSON.stringify(initial)
  const changed = !project?.budget?.plan || edited
  const newBrief = draft.budgetMinor !== initial.budgetMinor || draft.reserveBps !== initial.reserveBps
  const edit = (changes: Partial<Draft>): void => {
    setError('')
    setDraft(old => ({ ...old, ...changes }))
  }
  const editPlan: EditPlan = patch => edit({ plan: { ...draft.plan, ...patch } })
  const apply = async (): Promise<void> => {
    if (!saved || !project?.budget || busy || totals.issues.length || !changed) return
    const invalid = container.current?.querySelector<HTMLInputElement>('input[aria-invalid="true"], input:invalid')
    if (invalid) {
      setTab(invalid.closest<HTMLElement>('[data-tab]')!.dataset.tab as Tab)
      setError('Check the highlighted field before applying.')
      requestAnimationFrame(() => invalid.focus())
      return
    }
    setBusy(true)
    setError('')
    try {
      const updated = await getApiClient().applyBudget(project.id, { ...draft, version: project.budget.version })
      saved.accept(updated)
      container.current?.closest('.page')?.scrollTo(0, 0)
    } catch (reason) {
      setStale(reason instanceof DomainError && reason.code === 'STALE_BUDGET')
      setError(errorText(reason))
      setBusy(false)
    }
  }
  return <div className="bu">
    <div className="bu-line">
      <select className="tool-select" aria-label="Budget tools" value={tab} onChange={event => setTab(event.target.value as Tab)}>
        {tabs.map(name => <option key={name} value={name}>{tabNames[name]}</option>)}
      </select>
    </div>
    <fieldset ref={container} key={reset} disabled={busy}>
      <legend className="sr-only">Campaign budget in euros</legend>
      <div data-tab="Overview" hidden={tab !== 'Overview'}><Allocation {...{ project, draft, totals, edit, editPlan }} recommendation={brief.actions?.budget} /></div>
      <div data-tab="Creators" hidden={tab !== 'Creators'}>{project
        ? <Packages {...{ project, draft, totals, evidence }} update={packages => edit({ packages })} />
        : <Empty title="Save this brief first">Sign in and shortlist creators to compare their offers.</Empty>}</div>
      <div data-tab="Simulator" hidden={tab !== 'Simulator'}><Simulator music={isMusic(brief)} {...{ draft, totals, evidence, edit, editPlan }} /></div>
      <div data-tab="Expenses" hidden={tab !== 'Expenses'}><Expenses {...{ draft, totals, editPlan }} start={brief.startDate} /></div>
    </fieldset>
    <footer className="bu-footer">
      {!saved && <p>Sign in to save changes before leaving.</p>}
      {saved && newBrief && <p className="bu-warn">This change creates a new brief. Run a fresh search to assign creators to new plans.</p>}
      {totals.unknown > 0 && <p className="bu-warn">Remaining excludes {totals.unknown} unpriced {totals.unknown === 1 ? 'creator' : 'creators'}.</p>}
      {!!totals.issues.length && <p className="bu-warn" role="alert">{totals.issues.join(' ')}</p>}
      <ErrorText>{error}</ErrorText>
      <div className="bu-line">
        <div className="bu-balance" role="status"><div><span className="label">Known costs</span><strong>{euro(totals.available - totals.remaining)}</strong></div>
          <div><span className="label">Remaining</span><strong className={totals.remaining < 0 ? 'bu-warn' : ''}>{euro(totals.remaining)}</strong></div></div>
        <div className="bu-wrap">
          {stale ? <Button onClick={saved?.reload}>Reload saved budget</Button> : <>
            {edited && <Button icon={<RotateCcw size={14} />} disabled={busy} onClick={() => { edit(initial); setReset(n => n + 1) }}>Reset</Button>}
            {saved && <Button variant="primary" icon={<Check size={16} />} busy={busy && 'Applying…'} disabled={!changed || !!totals.issues.length} onClick={apply}>Save budget</Button>}
          </>}
        </div>
      </div>
    </footer>
  </div>
}
