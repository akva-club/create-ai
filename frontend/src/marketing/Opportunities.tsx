import { useRef, useState, type ReactNode } from 'react'
import { ExternalLink, Search } from 'lucide-react'
import type { MarketingChannel, MarketingSearch, Opportunity, PlacementStage } from '../api/types'
import { BrowserResearch } from '../browser/BrowserResearch'
import { TERMINAL_BROWSER_STATES } from '../browser/contracts'
import { Badge, Button, Field, Section } from '../common/ui'
import { euro, shortDate } from '../common/format'
import { CopyText, Generate, type WorkspaceProps } from './controls'
import { pitchFor, queryFor, searches } from './insights'

const stages: PlacementStage[] = ['Saved', 'Ready', 'Contacted', 'Replied', 'Placed', 'Declined']

/** Keep the live browser and all controls attached to the server's original job. */
function SearchRow({ row }: { row: MarketingSearch }): ReactNode {
  return <div className="mk-search-row">
    <div><Badge status={row.status} /> <span className="cr-small">{shortDate(row.createdAt)} · {row.channel}</span>
      <p>{row.query}</p>
      {row.message && <p className="err" role="alert">{row.message}</p>}
      {row.skipped > 0 && <p className="cr-small">{row.skipped} sources could not be inspected.</p>}
    </div>
    <BrowserResearch jobId={row.jobId} automatic={row.automatic} />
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
      <span className="mk-score">{item.score}/4 signals</span>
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
    <p className="mk-quote">{item.excerpt}</p>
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

/** Search, inspect and rank public pages without sending the private brief to a search engine. */
export function Opportunities(props: WorkspaceProps): ReactNode {
  const { project, data, save, busy } = props
  const [channel, setChannel] = useState<MarketingChannel>('Playlist')
  const markets = project.brief!.targetCountries
  const [market, setMarket] = useState(markets[0] ?? '')
  const [target, setTarget] = useState(() => queryFor(project, 'Playlist'))
  const [automatic, setAutomatic] = useState(true)
  const [filter, setFilter] = useState('All')
  const [kind, setKind] = useState('')
  const retry = useRef<{ input: string; key: string } | null>(null)
  const active = data.searches.some(row => !TERMINAL_BROWSER_STATES.has(row.status))
  const visible = data.opportunities.filter(item => (!kind || item.channel === kind) &&
    (filter === 'All' || (filter === 'Tracked' ? item.placement : item.placement?.stage === filter)))
  const [latest, ...history] = data.searches

  /** Keep an idempotency key across uncertain HTTP outcomes for an unchanged query. */
  async function search(): Promise<void> {
    const input = JSON.stringify([channel, target, automatic])
    if (retry.current?.input !== input) retry.current = { input, key: crypto.randomUUID() }
    if (await save({ action: 'discover', channel, target, automatic, key: retry.current.key })) {
      retry.current = null
      setFilter('All')
      setKind('')
    }
  }

  return <>
    <Section title="Find opportunities">
      <form className="mk-discover" onSubmit={event => { event.preventDefault(); void search() }}>
        <Field label="Channel"><select value={channel} onChange={event => {
          const selected = event.target.value as MarketingChannel
          setChannel(selected)
          setTarget(queryFor(project, selected, market))
        }}>{Object.keys(searches).map(name => <option key={name}>{name}</option>)}</select></Field>
        <Field label="Market"><select value={market} onChange={event => {
          setMarket(event.target.value)
          setTarget(queryFor(project, channel, event.target.value))
        }}>
          <option value="">Global</option>
          {markets.map(code => <option key={code}>{code}</option>)}
        </select></Field>
        <Field label="Public search query or HTTPS page"><input value={target} maxLength={500} required onChange={event => setTarget(event.target.value)} /></Field>
        <Button type="submit" variant="primary" icon={<Search size={16} />} disabled={!!busy || active || !target.trim()}
          busy={(busy === 'discover' || active) && 'Researching…'}>Find opportunities</Button>
      </form>
      <div className="cr-run">
        <label className="mk-check"><input type="checkbox" checked={automatic} onChange={event => setAutomatic(event.target.checked)} /> Inspect up to three results automatically</label>
        <span className="cr-small">Chromium · No AI calls or provider credits</span>
      </div>
      <p className="cr-small">Edit the query before sending it to Bing. Add a platform name to narrow the results. {automatic ? 'A direct link opens just that page.' : 'Open Chromium research to guide the session and finish it manually.'}</p>
      {latest && <SearchRow key={latest.jobId} row={latest} />}
      {!!history.length && <details><summary>Earlier searches ({history.length})</summary>
        {history.map(row => <SearchRow key={row.jobId} row={row} />)}</details>}
    </Section>
    {!data.plan && <Generate {...props} />}
    {data.opportunities.length ? <Section title="Inspected pages">
      <div className="cr-run">
        <select aria-label="Filter by stage" value={filter} onChange={event => setFilter(event.target.value)}>
          {['All', 'Tracked', ...stages].map(stage => <option key={stage}>{stage}</option>)}
        </select>
        <select aria-label="Filter by channel" value={kind} onChange={event => setKind(event.target.value)}>
          <option value="">All channels</option>
          {[...new Set(data.opportunities.map(item => item.channel))].map(value => <option key={value}>{value}</option>)}
        </select>
        <span className="cr-small">{visible.length} pages · {data.opportunities.filter(row => row.placement).length} tracked</span>
      </div>
      <details><summary>How the signals are counted</summary>
        <p className="cr-small">One point per matching brief term (up to two), one for submission or contact text and one for an email. Check eligibility and fees on the original page.</p>
      </details>
      <div className="cr-grid">{visible.map(item => <Lead key={item.captureId} item={item} {...props} />)}</div>
      {!visible.length && <p>No pages match these filters.</p>}
    </Section> : <div className="mk-tip">
      <span className="label">{latest ? 'Source review' : 'From your brief'}</span>
      <p>{latest && !active ? 'No readable original pages yet. Refine the query or inspect a direct page.' : project.brief?.actions?.marketing ?? project.brief?.freeText}</p>
    </div>}
  </>
}
