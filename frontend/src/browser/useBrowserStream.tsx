import { isJsonObject } from '../common/json.ts'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Bot, MousePointer2 } from 'lucide-react'
import type { BrowserJob } from '../api/types'
import { browserTarget, parseBrowserJob, pointerPosition, type PointerPosition } from './contracts'

interface SourceIssue {
  url: string
  message: string
}

interface Stream {
  connected: boolean
  activity: string
  searchBlocked: boolean
  issue: SourceIssue | null
  results: { title: string; url: string }[]
  viewport: ReactNode
}

/** Follow one owned Chromium session. Ignore late events and release obsolete JPEGs. */
export function useBrowserStream(jobId: string | null, attempt: number, setJob: (job: BrowserJob) => void,
  setError: (message: string) => void, status: BrowserJob['status'] | undefined): Stream {
  const [image, setImage] = useState('')
  const [cursor, setCursor] = useState<PointerPosition | null>(null)
  const [searchBlocked, setSearchBlocked] = useState(false)
  const [issue, setIssue] = useState<SourceIssue | null>(null)
  const [connected, setConnected] = useState(false)
  const [activity, setActivity] = useState('')
  const [results, setResults] = useState<{ title: string; url: string }[]>([])
  const frameUrl = useRef('')

  useEffect(() => {
    if (!jobId) return
    const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:'
    const socket = new WebSocket(`${protocol}//${location.host}/api/browser/${encodeURIComponent(jobId)}/stream/`)
    socket.binaryType = 'arraybuffer'
    let live = true
    let target = ''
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
        if (!isJsonObject(payload)) throw new Error('Invalid browser stream message.')
        if (payload.type === 'state') setJob(parseBrowserJob(payload.job))
        if (payload.type === 'error') setError(String(payload.message))
        if (payload.type === 'event' && isJsonObject(payload.data)) {
          const data = payload.data
          if (payload.kind === 'pointer') setCursor(pointerPosition(data))
          if (payload.kind === 'navigation' && typeof data.url === 'string') {
            target = browserTarget(data.url)
            setIssue(null)
            if (target !== data.url) setResults([])
            setActivity(`Opening ${target}`)
          }
          if (payload.kind === 'scroll') setActivity(`Scrolling · ${target}`)
          if (payload.kind === 'capture') setActivity(`Read · ${data.title || target}`)
          if (payload.kind === 'source_error' && typeof data.url === 'string' && data.url.startsWith('https://')) {
            if (typeof data.code === 'string' && data.code.startsWith('SEARCH_')) setSearchBlocked(true)
            if (typeof data.message === 'string') setIssue({ url: data.url, message: data.message })
            setActivity(`Could not read · ${browserTarget(data.url)}`)
          }
          if (payload.kind === 'guidance_received') setActivity('Guidance received; waiting for a safe action boundary.')
          if (payload.kind === 'guidance_applied') setActivity('Guidance applied.')
          if (payload.kind === 'search_results' && Array.isArray(data.results)) {
            setResults(data.results.filter((item: unknown): item is { title: string; url: string } =>
              isJsonObject(item) && typeof item.title === 'string' && typeof item.url === 'string' && /^https:\/\//.test(item.url)))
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
  }, [jobId, attempt, setError, setJob])

  useEffect(() => () => { if (frameUrl.current) URL.revokeObjectURL(frameUrl.current) }, [])

  const running = !!jobId && connected && status === 'RUNNING'
  const viewport = (image || running) && <div className="browser-viewport">
    {image && <img src={image} alt="Chromium page" width={1280} height={800} />}
    {running && cursor && <span className="agent-pointer" aria-hidden
      data-left={cursor.left > 60} data-above={cursor.top > 75}
      style={{ left: `${cursor.left}%`, top: `${cursor.top}%` }}>
      <MousePointer2 size={21} strokeWidth={1.5} fill="#121916" />
      <b><Bot size={15} strokeWidth={2} />Agent</b>
    </span>}
  </div>
  return { connected, activity, searchBlocked, issue, results, viewport }
}
