import { useEffect, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { ExternalLink, Globe } from 'lucide-react'
import { getApiClient } from '../api/client'
import type { BrowserControl, BrowserJob } from '../api/types'
import { browserStatus, browserTarget, TERMINAL_BROWSER_STATES } from './contracts'
import { useBrowserStream } from './useBrowserStream'

interface ResearchProps {
  jobId: string
  automatic: boolean
  url: string
  finished: boolean
  onEdit?: () => void
}

/** Let the user follow a public URL independently of the read-only Chromium stream. */
function OpenSource({ url }: { url: string }): ReactNode {
  return <a className="browser-link" href={url} target="_blank" rel="noreferrer">
    {browserTarget(url) === url ? 'Open page in your browser' : 'Open search in your browser'} <ExternalLink size={14} aria-hidden />
  </a>
}

/** Observe actual Chromium work and submit durable guidance without treating frames as HTML. */
export function BrowserResearch({ jobId, automatic, url, finished, onEdit }: ResearchProps): ReactNode {
  const [api] = useState(getApiClient)
  const [job, setJob] = useState<BrowserJob | null>(null)
  const [open, setOpen] = useState(false)
  const [guidance, setGuidance] = useState('')
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  const [restoring, setRestoring] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const commandRetry = useRef<{ id: string; payload: BrowserControl } | null>(null)
  const active = job !== null && !TERMINAL_BROWSER_STATES.has(job.status)

  // Completed jobs replay their events and last available frame, then the server closes normally.
  const { connected, activity, issue, results, viewport } = useBrowserStream(open ? jobId : null, attempt, setJob, setError, job?.status)

  useEffect(() => {
    if (!open || !finished || !active) return
    let current = true
    api.browserJob(jobId).then(saved => {
      if (current) { setJob(saved); setError('') }
    }).catch((failure: unknown) => {
      if (current) setError(failure instanceof Error ? failure.message : 'Browser state could not be restored.')
    })
    return (): void => { current = false }
  }, [active, api, finished, jobId, open])

  /** Fetch the saved job only on demand, including captures from completed sessions. */
  async function inspect(): Promise<void> {
    setRestoring(true)
    setError('')
    try {
      setJob(await api.browserJob(jobId))
      setOpen(true)
    } catch (failure: unknown) {
      setError(failure instanceof Error ? failure.message : 'Browser state could not be restored.')
    } finally { setRestoring(false) }
  }

  /** Send a single explicit command; stale-session failures require refreshed state before retry. */
  async function command(action: BrowserControl['action'], nextTarget?: string): Promise<void> {
    if (!job || pending) return
    setPending(true)
    setError('')
    try {
      const previous = commandRetry.current
      if (!previous || previous.id !== job.id || previous.payload.epoch !== job.epoch || previous.payload.action !== action || previous.payload.target !== nextTarget) {
        commandRetry.current = { id: job.id, payload: { action, epoch: job.epoch, key: crypto.randomUUID(), ...(nextTarget ? { target: nextTarget } : {}) } }
      }
      const retry = commandRetry.current!
      setJob(await api.controlBrowser(job.id, retry.payload))
      commandRetry.current = null
      if (action === 'guide') setGuidance('')
    } catch (failure: unknown) {
      setError(failure instanceof Error ? failure.message : 'Browser command failed.')
    } finally { setPending(false) }
  }

  const recovery = onEdit && <div className="browser-recovery">
    <OpenSource url={url} />
    <button type="button" className="btn-ghost cr-btn" onClick={(): void => { setOpen(false); onEdit() }}>Edit query or paste a link</button>
  </div>
  if (!open) return <>
    {error && <p className="err" role="alert">{error}</p>}
    {finished && recovery}
    <button type="button" className="btn-ghost cr-btn" disabled={restoring || pending} onClick={inspect}>
      {restoring ? 'Opening…' : 'View Chromium research'}
    </button>
  </>
  return createPortal(<section className="browser-research" aria-label="Source research">
    <button type="button" className="btn-ghost browser-hide" aria-label="Hide browser panel" onClick={() => setOpen(false)}>Hide</button>
    <div className="browser-toolbar">
      <Globe size={17} aria-hidden />
      <strong>Chromium research</strong>
      {job && <span className="browser-status" role="status">{browserStatus(job, connected, error)}</span>}
    </div>
    {job && <>
      {active ? <p className="muted small">{automatic
        ? browserTarget(url) === url ? 'Chromium is checking the linked page.' : 'Chromium checks up to three public sources.'
        : 'Guide the session with a revised search or a public HTTPS link.'}</p>
        : <p className="small">{browserTarget(url)}</p>}
      {job.message && <p role="alert">{job.message}</p>}
      {!active && onEdit && (finished || job.status !== 'SUCCEEDED') && <>
        {browserTarget(url) !== url && <p className="small muted">
          Open the search in your browser and copy a result’s HTTPS link. Paste it into the search field to inspect that page directly.
        </p>}
        {recovery}
      </>}
      {active && issue && !automatic && <div className="browser-issue" role="status">
        <p>{issue.message}</p>
        <OpenSource url={issue.url} />
        <p>Paste a direct HTTPS link below or try another query.</p>
      </div>}
      {active && !issue && <p className="small">{activity}</p>}
      {!issue && (active || job.status === 'SUCCEEDED') && viewport}
      {active && <>
        <div className="browser-toolbar">
          <button type="button" className="btn-ghost" disabled={pending} onClick={() => command(job.status === 'PAUSED' ? 'resume' : 'pause')}>{job.status === 'PAUSED' ? 'Resume' : 'Pause'}</button>
          <button type="button" className="btn-ghost" disabled={pending} onClick={() => command('finish')}>Finish</button>
          <button type="button" className="btn-ghost" disabled={pending} onClick={() => command('cancel')}>Cancel</button>
          {!connected && error && <button type="button" className="btn-ghost" onClick={async () => {
            try { setJob(await api.browserJob(job.id)); setAttempt((value) => value + 1) }
            catch (failure: unknown) { setError(failure instanceof Error ? failure.message : 'Reconnect failed.') }
          }}>Reconnect</button>}
        </div>
        {!automatic && <div className="browser-toolbar">
          <input aria-label="Browser guidance" value={guidance} maxLength={2000} onChange={(event) => setGuidance(event.target.value)} placeholder="Refine the search or paste the next HTTPS reference" />
          <button type="button" className="btn-ghost" disabled={pending || !guidance.trim()} onClick={() => command('guide', guidance.trim())}>Guide agent</button>
        </div>}
      </>}
      {results.length > 0 && <ul className="browser-results" aria-label="Search results">{results.map((result) => <li key={result.url}>
        <a href={result.url} target="_blank" rel="noreferrer">{result.title}</a>{active && !automatic && <button type="button" className="btn-ghost" disabled={pending} onClick={() => command('guide', result.url)}>Inspect</button>}
      </li>)}</ul>}
      {job.captures.map((capture) => <details key={capture.id}>
        <summary>{capture.title || capture.url} · {new Date(capture.observedAt).toLocaleString('en')}</summary>
        <a href={capture.url} target="_blank" rel="noreferrer">Original source</a>
        <p className="browser-extracted">{capture.text}</p>
      </details>)}
    </>}
    {error && <p className="err" role="alert">{error}</p>}
  </section>, document.body)
}
