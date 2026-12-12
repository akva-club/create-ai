import { useEffect, useRef, useState, type ReactNode } from 'react'
import type { BrowserJob } from '../api/types'
import { browserObject, parseBrowserJob } from './contracts'

interface Stream {
  connected: boolean
  activity: string
  results: { title: string; url: string }[]
  viewport: ReactNode
}

/** Follow one owned Chromium session. Ignore late events and release obsolete JPEGs. */
export function useBrowserStream(jobId: string | null, attempt: number, setJob: (job: BrowserJob) => void, setError: (message: string) => void): Stream {
  const [image, setImage] = useState('')
  const [cursor, setCursor] = useState<{ x: number; y: number } | null>(null)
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
  }, [jobId, attempt, setError, setJob])

  useEffect(() => () => { if (frameUrl.current) URL.revokeObjectURL(frameUrl.current) }, [])

  const viewport = image && <div className="browser-viewport">
        <img src={image} alt="Live Chromium page" width={1280} height={800} />
        {cursor && <span className="agent-pointer" style={{ left: `${cursor.x / 12.8}%`, top: `${cursor.y / 8}%` }}><svg width="18" height="22" viewBox="0 0 18 22" aria-hidden><path d="M1 1v17l5-5 4 8 3-2-4-7h7Z" fill="currentColor" stroke="white" /></svg><b>Agent</b></span>}
      </div>
  return { connected, activity, results, viewport }
}
