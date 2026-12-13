import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ExternalLink, History, LoaderCircle } from 'lucide-react'
import type { MarketingSearch, Opportunity, PlacementStage } from '../api/types'
import { BrowserResearch } from '../browser/BrowserResearch'
import { TERMINAL_BROWSER_STATES } from '../browser/contracts'
import { Badge, Button, Field } from '../common/ui'
import { euro, shortDate, shortDateTime } from '../common/format'
import { CopyText, Generate, type WorkspaceProps } from './controls'
import { DiscoveryForm, type DiscoveryEditor } from './DiscoveryForm'
import { pitchFor, searchStatus } from './insights'
import './opportunities.css'

const stages: PlacementStage[] = ['Saved', 'Ready', 'Contacted', 'Replied', 'Placed', 'Declined']

export interface ResultsView {
  jobId: string | null
}

interface OpportunityProps extends WorkspaceProps {
  openTrends(): void
  view: ResultsView | null
  setView(view: ResultsView): void
}

/** Keep progress, any failure detail and the live browser tied to the selected search. */
function SearchRow({ row, edit, submitting }: { row: MarketingSearch; edit(): void; submitting: boolean }): ReactNode {
  const { text, tone } = searchStatus(row)
  const active = !TERMINAL_BROWSER_STATES.has(row.status)
  return <div className="mk-search-row">
    <div>
      <span role="status"><Badge tone={tone}>
        {tone === 'info' && <LoaderCircle size={12} className="cr-spin" aria-hidden />}{text}
      </Badge></span>
      <span className="cr-small"> · {row.channel} · {shortDateTime(row.createdAt)}</span>
      <p>{row.query}</p>
      {row.message && <p className="err" role="alert">{row.message}</p>}
      {row.skipped > 0 && <p className="cr-small">{row.skipped} {row.skipped === 1 ? 'source' : 'sources'} could not be inspected.</p>}
      {active && <p className="cr-small">{row.status === 'PAUSED'
        ? 'Open Chromium to resume or finish this search.'
        : row.automatic ? 'Inspected pages will appear here automatically.'
        : 'Open Chromium, choose the pages to inspect, then select Finish.'}</p>}
    </div>
    {!submitting && <BrowserResearch jobId={row.jobId} automatic={row.automatic} url={row.url} finished={!active}
      onEdit={row.captureIds.length ? undefined : edit} />}
  </div>
}

/** Edit a contact draft, actual fee and status without sending external messages. */
function Lead({ item, ...props }: WorkspaceProps & { item: Opportunity }): ReactNode {
  const { project, data, busy, save } = props
  const saved = item.placement
  const [stage, setStage] = useState<PlacementStage>(saved?.stage ?? 'Saved')
  const [fee, setFee] = useState(saved?.costMinor == null ? '' : (saved.costMinor / 100).toFixed(2))
  const [notes, setNotes] = useState(saved?.notes ?? '')
  const [draft, setDraft] = useState<string | null>(saved?.pitch || null)
  const pitch = draft ?? (data.plan ? pitchFor(project, item, data.plan.strategy) : '')
  return <article className="cr-card mk-lead">
    <div className="cr-run"><Badge tone="info">{item.channel}</Badge>
      {saved && <Badge tone="ok">{saved.stage}</Badge>}
      <span className="mk-score" data-empty={item.score === 0}>
        {item.score === 0 ? 'No matching signals' : item.score + '/4 signals'}
      </span>
    </div>
    <a className="mk-title" href={item.url} target="_blank" rel="noreferrer">{item.title} <ExternalLink size={14} /></a>
    <span className="cr-small">{new URL(item.url).hostname} · Inspected {shortDate(item.observedAt)}</span>
    <div className="cr-filters">
      {item.matches.map(term => <span key={term}>{term}</span>)}
      {item.submissionCue && <span>Submission or contact text</span>}
      {item.contact && <span>Email found</span>}
    </div>
    {item.channel === 'Mentions' && <p className="cr-small">{item.releaseMatches.length
      ? 'Exact terms found · ' + item.releaseMatches.join(' · ') : 'No exact release terms found'}</p>}
    {!!item.tactics.length && <p className="cr-small">Compare in Audience · {item.tactics.map(tactic => tactic.label).join(' · ')}</p>}
    {item.score === 0 ? <details>
      <summary>Show page excerpt</summary>
      <p className="mk-quote">{item.excerpt}</p>
    </details> : <p className="mk-quote">{item.excerpt}</p>}
    <div className="mk-facts">
      <div><span className="label">Public email</span><p>{item.contact ?? 'Not found'}</p></div>
      <div><span className="label">Fee</span><p>{saved?.costMinor != null ? euro(saved.costMinor) : 'Unconfirmed'}</p></div>
    </div>
    {item.priceExcerpt && <p className="cr-small">Price mentioned · {item.priceExcerpt}</p>}
    <details>
      <summary>{saved ? 'Edit placement and pitch' : 'Review and prepare pitch'}</summary>
      <form className="mk-stack" onSubmit={event => {
        event.preventDefault()
        void save({ action: 'placement', captureId: item.captureId, costMinor: fee === '' ? null : Math.round(Number(fee) * 100), stage, notes, pitch })
      }}>
        <div className="mk-pair">
          <Field label="Stage"><select value={stage} onChange={event => setStage(event.target.value as PlacementStage)}>
            {stages.map(value => <option key={value}>{value}</option>)}
          </select></Field>
          <Field label="Verified fee in EUR"><input type="number" min="0" max="1000000" step="0.01" value={fee} placeholder="Unknown" onChange={event => setFee(event.target.value)} /></Field>
        </div>
        <Field label="Terms, contacts and notes"><textarea rows={2} maxLength={600} value={notes} onChange={event => setNotes(event.target.value)} /></Field>
        {!data.plan && !pitch && <Generate {...props} />}
        <Field label="Pitch draft"><textarea rows={7} maxLength={2000} value={pitch} onChange={event => setDraft(event.target.value)} /></Field>
        <p className="cr-small">Review the source and terms first. Saving does not send anything.</p>
        <div className="cr-run"><Button type="submit" variant="primary" disabled={!!busy || pitch.length > 2000}>Save placement</Button><CopyText text={pitch} /></div>
      </form>
    </details>
  </article>
}

/** Keep the entire brief's review queue available independently of a search with no matches. */
function Pages({ row, ...props }: WorkspaceProps & { row?: MarketingSearch }): ReactNode {
  const { opportunities } = props.data
  const [filter, setFilter] = useState('All')
  const [kind, setKind] = useState('')
  const visible = row ? opportunities.filter(item => row.captureIds.includes(item.captureId))
    : opportunities.filter(item => (!kind || item.channel === kind) &&
      (filter === 'All' || (filter === 'Tracked' ? item.placement : item.placement?.stage === filter)))
  if (row && !visible.length) return null
  return <>
    {!row && <div className="cr-run">
      <select aria-label="Filter by stage" value={filter} onChange={event => setFilter(event.target.value)}>
        {['All', 'Tracked', ...stages].map(stage => <option key={stage}>{stage}</option>)}
      </select>
      <select aria-label="Filter by channel" value={kind} onChange={event => setKind(event.target.value)}>
        <option value="">All channels</option>
        {[...new Set(opportunities.map(item => item.channel))].map(value => <option key={value}>{value}</option>)}
      </select>
      <span className="cr-small">{visible.length} pages · {opportunities.filter(item => item.placement).length} tracked</span>
    </div>}
    <div className="cr-grid">{visible.map(item => <Lead key={item.captureId} item={item} {...props} />)}</div>
    {!visible.length && <p>No pages match these filters.</p>}
    <details><summary>How the signals are counted</summary>
      <p className="cr-small">One point per matching brief term (up to two), one for submission or contact text and one for an email. Check eligibility and fees on the original page.</p>
    </details>
  </>
}

/** Reveal a submitted search or an explicit history selection once, without scrolling on every poll. */
export function Opportunities({ view, setView, openTrends, ...props }: OpportunityProps): ReactNode {
  const { project, data } = props
  const results = useRef<HTMLElement>(null)
  const editor = useRef<DiscoveryEditor>(null)
  const [latest, ...history] = data.searches
  const row = view?.jobId === null ? undefined : data.searches.find(item => item.jobId === view?.jobId) ?? latest
  useEffect(() => {
    if (view) results.current?.focus({ preventScroll: true })
  }, [view])
  useEffect(() => {
    // The first cards can extend the page after the browser has reached the old scroll limit.
    if (results.current === document.activeElement) results.current?.scrollIntoView({ block: 'start' })
  }, [view, row?.captureIds.length])

  return <>
    <DiscoveryForm ref={editor} {...props} openTrends={openTrends} />
    {latest || data.opportunities.length ? <section className="cr mk-results" aria-label="Search results" tabIndex={-1} ref={results}>
      <div className="cr-run">
        <h2 className="dr-h">Search results</h2>
        {row !== latest && <Button onClick={() => setView({ jobId: latest.jobId })}>Latest search</Button>}
        {row && data.opportunities.length > 0 &&
          <Button onClick={() => setView({ jobId: null })}>All pages ({data.opportunities.length})</Button>}
      </div>
      {row && <SearchRow key={row.jobId} row={row} submitting={props.busy === 'discover'}
        edit={(): void => editor.current?.edit(row)} />}
      <Pages row={row} {...props} />
      {history.length > 0 && <details className="mk-history">
        <summary><History size={15} aria-hidden /> Earlier searches ({history.length})</summary>
        {history.map(item => <div key={item.jobId} className="mk-search-row">
          <div>
            <span className="cr-small">{shortDateTime(item.createdAt)} · {item.channel} · {searchStatus(item).text}</span>
            <p>{item.query}</p>
          </div>
          <Button disabled={row === item} onClick={() => setView({ jobId: item.jobId })}>
            {row === item ? 'Viewing' : 'View results'}
          </Button>
        </div>)}
      </details>}
    </section> : <div className="mk-tip mk-brief-tip">
      <span className="label">From your brief</span>
      <p>{project.brief?.actions?.marketing ?? project.brief?.freeText}</p>
    </div>}
    {!data.plan && !!data.opportunities.length && <Generate {...props} />}
  </>
}
