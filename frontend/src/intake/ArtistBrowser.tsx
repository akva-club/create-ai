import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Globe, Maximize2, Minimize2, PanelRightClose, PanelRightOpen, RotateCcw } from 'lucide-react'
import type { ArtistSearch, ArtistSource, BrowserJob } from '../api/types'
import { browserTarget, TERMINAL_BROWSER_STATES } from '../browser/contracts'
import { useBrowserStream } from '../browser/useBrowserStream'

type Mode = 'split' | 'collapsed' | 'full'

/** Preserve the viewer layout across track credit and artist searches. */
export function ArtistBrowser({ search, sources = [] }: { search: ArtistSearch; sources?: ArtistSource[] }): ReactNode {
  const [mode, setMode] = useState<Mode>('split')
  return <ResearchPanel key={search.jobId} search={search} sources={sources} mode={mode} setMode={setMode} />
}

/** Keep a single stream attached while expanding the viewport in the browser's top layer. */
function ResearchPanel({ search, sources, mode, setMode }: {
  search: ArtistSearch; sources: ArtistSource[]; mode: Mode; setMode(mode: Mode): void
}): ReactNode {
  const [job, setJob] = useState<BrowserJob | null>(null)
  const [attempt, setAttempt] = useState(0)
  const [error, setError] = useState('')
  const finished = !!sources.length || !!search.code || !!job && TERMINAL_BROWSER_STATES.has(job.status)
  const { connected, activity, searchBlocked, viewport } = useBrowserStream(
    finished || mode === 'collapsed' ? null : search.jobId, attempt, setJob, setError, job?.status,
  )
  const full = mode === 'full'
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    if (full) dialog.current?.showModal()
  }, [full])
  if (mode === 'collapsed') return <button type="button" className="btn-ghost artist-restore" aria-expanded="false"
    onClick={(): void => setMode('split')}><PanelRightOpen size={16} /> Show research browser</button>

  const label = sources.length ? 'Reviewed' : finished ? 'Ended' : error ? 'Disconnected' : !connected ? 'Connecting' :
    job?.status === 'QUEUED' ? 'Queued' : job?.status === 'PAUSED' ? 'Paused' : 'Live'
  const address = activity || browserTarget(search.target)
  const panel = <section className="artist-browser" aria-label="Artist research browser">
    <header>
      <Globe size={17} aria-hidden />
      <strong>Artist research</strong>
      <span className="artist-status" data-live={label === 'Live'}>{label}</span>
      <button type="button" className="btn-ghost" aria-label={full ? 'Exit full screen' : 'Full screen'}
        onClick={(): void => setMode(full ? 'split' : 'full')}>{full ? <Minimize2 size={16} /> : <Maximize2 size={16} />}</button>
      <button type="button" className="btn-ghost" aria-label="Collapse research browser" aria-expanded="true"
        onClick={(): void => setMode('collapsed')}><PanelRightClose size={17} /></button>
    </header>
    <div className="artist-address" title={address} role="status">{address}</div>
    {search.message || job?.message
      ? <p className="small muted" role="status">{search.message || job?.message}</p>
      : searchBlocked && <p className="small muted">Google search was unavailable for this request.</p>}
    <div className="artist-frame">
      {viewport || <span className="muted">{finished ? 'No frame received' : error ? 'Stream unavailable' : 'Waiting for Chromium…'}</span>}
    </div>
    {!finished && error && <p className="small" role="alert">{error}
      <button type="button" className="btn-ghost" onClick={(): void => setAttempt((n) => n + 1)}><RotateCcw size={14} /> Reconnect</button>
    </p>}
    {sources.length > 0 ? <div className="artist-findings">
      {sources.map((page, index) => <details key={page.url} open={index === 0 || !viewport}>
        <summary>{page.title || new URL(page.url).hostname}</summary>
        <p>{page.excerpt}</p>
        <a href={page.url} target="_blank" rel="noreferrer">Open source</a>
      </details>)}
    </div> : !!job?.captures.length && <div className="artist-visits" aria-label="Pages opened">
      {job.captures.map((page) => <a key={page.id} href={page.url} target="_blank" rel="noreferrer" title={page.title}>{new URL(page.url).hostname}</a>)}
    </div>}
  </section>
  return full ? <dialog className="artist-full" ref={dialog} onCancel={(): void => setMode('split')} aria-label="Full screen research">{panel}</dialog> : panel
}
