import { useEffect, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { getApiClient } from '../api/client'
import type { BrowserControl, BrowserJob } from '../api/types'
import { browserObject, parseBrowserJob, TERMINAL_BROWSER_STATES } from './contracts'
import { notice } from '../common/notices'
import { STATUS_LABEL } from '../common/format'

/** Observe actual Chromium work and submit durable guidance without treating frames as HTML. */
export function BrowserResearch({ target, projectId }: { target: string; projectId: string }): ReactNode {
  const [api] = useState(getApiClient)
  const [job, setJob] = useState<BrowserJob | null>(null)
  const [open, setOpen] = useState(false)
  const [image, setImage] = useState('')
  const [cursor, setCursor] = useState<{ x: number; y: number } | null>(null)
  const [guidance, setGuidance] = useState('')
  const [error, setError] = useState('')
  const [connected, setConnected] = useState(false)
  const [pending, setPending] = useState(false)
  const [restoring, setRestoring] = useState(true)
  const [attempt, setAttempt] = useState(0)
  const [activity, setActivity] = useState('')
  const [results, setResults] = useState<{ title: string; url: string }[]>([])
  const frameUrl = useRef('')
  const storageKey = useRef('')
  const retryKey = useRef<{ target: string; key: string } | null>(null)
  const commandRetry = useRef<{ id: string; payload: BrowserControl } | null>(null)
  const active = job !== null && !TERMINAL_BROWSER_STATES.has(job.status)

  useEffect(() => {
    let live = true
    api.session().then(async (session) => {
      if (!live || !session.user) return
      storageKey.current = `browser-session:${session.user.id}:${projectId}`
      const saved = sessionStorage.getItem(storageKey.current)
      if (saved) {
        const restored = await api.browserJob(saved)
        if (live) setJob(restored)
      }
    }).catch((failure: unknown) => {
      if (live) setError(failure instanceof Error ? failure.message : 'Browser state could not be restored.')
    }).finally(() => { if (live) setRestoring(false) })
    return () => { live = false }
  }, [api, projectId])

  useEffect(() => {
    if (!open || !job || TERMINAL_BROWSER_STATES.has(job.status)) return
    const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:'
    const socket = new WebSocket(`${protocol}//${location.host}/api/browser/${encodeURIComponent(job.id)}/stream/`)
    socket.binaryType = 'arraybuffer'
    let live = true
    socket.onopen = () => { if (live) { setConnected(true); setError('') } }
    socket.onmessage = (event: MessageEvent<unknown>) => {
      if (!live) return
      if (event.data instanceof ArrayBuffer) {
        const next = URL.createObjectURL(new Blob([event.data], { type: 'image/jpeg' }))
        if (frameUrl.current) URL.revokeObjectURL(frameUrl.current)
        frameUrl.current = next
        setImage(next)
        return
      }
      try {
        if (typeof event.data !== 'string') throw new Error('Invalid browser stream message.')
        const payload: unknown = JSON.parse(event.data)
        if (!browserObject(payload)) throw new Error('Invalid browser stream message.')
        if (payload.type === 'state') setJob(parseBrowserJob(payload.job))
        if (payload.type === 'error') setError(String(payload.message))
        if (payload.type === 'event' && browserObject(payload.data)) {
          const data = payload.data
          if (payload.kind === 'pointer' && typeof data.x === 'number' && typeof data.y === 'number') setCursor({ x: data.x, y: data.y })
          if (payload.kind === 'navigation' && typeof data.url === 'string') setActivity(`Opening ${data.url}`)
          if (payload.kind === 'guidance_received') setActivity('Guidance received; waiting for a safe action boundary.')
          if (payload.kind === 'guidance_applied') setActivity('Guidance applied.')
          if (payload.kind === 'search_results' && Array.isArray(data.results)) {
            setResults(data.results.filter((item: unknown): item is { title: string; url: string } =>
              browserObject(item) && typeof item.title === 'string' && typeof item.url === 'string' && /^https:\/\//.test(item.url)))
          }
        }
      } catch (failure: unknown) {
        setError(failure instanceof Error ? failure.message : 'Invalid browser stream.')
        socket.close()
      }
    }
    socket.onerror = () => { if (live) setError('The browser stream disconnected. Reconnect to restore its state.') }
    socket.onclose = (event) => {
      if (live) {
        setConnected(false)
        if (event.code !== 1000) setError('The browser stream closed. Check your session and reconnect.')
      }
    }
    return () => { live = false; socket.close(); setConnected(false) }
  }, [job?.id, active, attempt, open])

  useEffect(() => () => { if (frameUrl.current) URL.revokeObjectURL(frameUrl.current) }, [])

  /** Reuse the submission key after an uncertain HTTP outcome instead of creating another job. */
  async function start(): Promise<void> {
    if (!target.trim() || pending) return
    if (retryKey.current?.target !== target.trim()) retryKey.current = { target: target.trim(), key: crypto.randomUUID() }
    setPending(true)
    setError('')
    try {
      const state = await api.startBrowser(retryKey.current.target, retryKey.current.key)
      if (storageKey.current) sessionStorage.setItem(storageKey.current, state.id)
      setJob(state)
      setImage('')
      setCursor(null)
      setResults([])
      setActivity('Queued for Chromium.')
    } catch (failure: unknown) {
      setError(failure instanceof Error ? failure.message : 'Browser research could not start.')
    } finally { setPending(false) }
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

  if (!open) return <>
    {error && <p className="err" role="alert">{error}</p>}
    <button type="button" className="btn-primary cr-btn browser-launcher" disabled={restoring || pending || !job && !target.trim()}
      onClick={() => { setOpen(true); if (!job) void start() }}>
      {job ? 'View Chromium research' : 'Research sources in Chromium'}
    </button>
  </>
  return createPortal(<section className="browser-research" aria-label="Source research">
    <button type="button" className="btn-ghost browser-hide" aria-label="Hide browser panel" onClick={() => setOpen(false)}>Hide</button>
    <div className="browser-toolbar">
      <button type="button" className="btn-ghost" disabled={pending || active || !target.trim()} onClick={start}>Research sources in Chromium</button>
      {job && <span role="status">{STATUS_LABEL[job.status] ?? job.status.replaceAll('_', ' ')} · {connected ? 'Live' : 'Disconnected'}</span>}
    </div>
    <p className="muted small">Use the marketing query to start research. Guide an active session with a revised search or a public HTTPS reference.</p>
    {job && <>
      <p className="small">{activity}</p>
      {image && <div className="browser-viewport">
        <img src={image} alt="Live Chromium page" width={1280} height={800} />
        {cursor && <span className="agent-pointer" style={{ left: `${cursor.x / 12.8}%`, top: `${cursor.y / 8}%` }}><svg width="18" height="22" viewBox="0 0 18 22" aria-hidden><path d="M1 1v17l5-5 4 8 3-2-4-7h7Z" fill="currentColor" stroke="white" /></svg><b>Agent</b></span>}
      </div>}
      {active && <>
        <div className="browser-toolbar">
          <button type="button" className="btn-ghost" disabled={pending} onClick={() => command(job.status === 'PAUSED' ? 'resume' : 'pause')}>{job.status === 'PAUSED' ? 'Resume' : 'Pause'}</button>
          <button type="button" className="btn-ghost" disabled={pending} onClick={() => command('finish')}>Finish</button>
          <button type="button" className="btn-ghost" disabled={pending} onClick={() => command('cancel')}>Cancel</button>
          {!connected && <button type="button" className="btn-ghost" onClick={async () => {
            try { setJob(await api.browserJob(job.id)); setAttempt((value) => value + 1) }
            catch (failure: unknown) { setError(failure instanceof Error ? failure.message : 'Reconnect failed.') }
          }}>Reconnect</button>}
        </div>
        <div className="browser-toolbar">
          <input aria-label="Browser guidance" value={guidance} maxLength={2000} onChange={(event) => setGuidance(event.target.value)} placeholder="Refine the search or paste the next HTTPS reference" />
          <button type="button" className="btn-ghost" disabled={pending || !guidance.trim()} onClick={() => command('guide', guidance.trim())}>Guide agent</button>
        </div>
      </>}
      {results.length > 0 && <ul aria-label="Search results">{results.map((result) => <li key={result.url}>
        <a href={result.url} target="_blank" rel="noreferrer">{result.title}</a>{active && <button type="button" className="btn-ghost" disabled={pending} onClick={() => command('guide', result.url)}>Inspect</button>}
      </li>)}</ul>}
      {job.captures.map((capture) => <details key={capture.id}>
        <summary>{capture.title || capture.url} · {new Date(capture.observedAt).toLocaleString('en')}</summary>
        <a href={capture.url} target="_blank" rel="noreferrer">Original source</a>
        <p className="browser-extracted">{capture.text}</p>
      </details>)}
      {job.message && <p role="alert">{notice(job.code).title}: {job.message}</p>}
      {!active && <button type="button" className="btn-ghost" onClick={() => { retryKey.current = null; setJob(null); if (storageKey.current) sessionStorage.removeItem(storageKey.current) }}>New research</button>}
    </>}
    {error && <p className="err" role="alert">{error}</p>}
  </section>, document.body)
}
