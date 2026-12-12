import { useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from 'react'
import { Pause, Play } from 'lucide-react'
import type { IntakeMessage, IntakeResponse, SourceObservation } from '../api/types'
import { parseMusicLink } from '../uploads/musicLink'
import { EASE_UI } from '../board/engine'

/** Show only observed fields, keeping missing provider data visibly unknown. */
function SourceFacts({ source }: { source: SourceObservation }): ReactNode {
  const [listening, setListening] = useState(false)
  const link = source.kind === 'track' ? parseMusicLink(source.url) : null
  const fields: [string, string | number | null][] = source.kind === 'track'
    ? [['Title', source.title], ['Artist', source.artist], ['Album', source.album], ['Genre', source.genre], ['Duration (ms)', source.durationMs], ['Release date', source.releaseDate]]
    : [['Name', source.title], ['Handle', source.handle], ['Bio', source.bio], ['Followers', source.followerCount]]
  return <details className="intake-source">
    <summary>Source data · {source.provider}</summary>
    <dl>{fields.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value ?? 'Unknown'}</dd></div>)}</dl>
    <a href={source.url} target="_blank" rel="noreferrer">Open source</a>
    {link?.embed && <>
      <button type="button" className="btn-ghost" onClick={() => setListening((value) => !value)}>
        {listening ? <Pause size={14} /> : <Play size={14} />} {listening ? 'Hide player' : 'Listen'}
      </button>
      {listening && <iframe src={link.embed.src} height={link.embed.height} title={`${source.provider} player`} allow="autoplay; encrypted-media" sandbox="allow-scripts allow-same-origin allow-popups" />}
    </>}
    <p className="muted">Retrieved {new Date(source.retrievedAt).toLocaleString('en')}</p>
  </details>
}

/**
 * Render the confirmed conversation and real source data without interpreting model text as HTML.
 * `launch` holds the input rectangle captured at send time; the pending user bubble flies from it once.
 */
export function IntakeAnalysis({ messages, result, pendingText, launch }: { messages: IntakeMessage[]; result: IntakeResponse | null; pendingText: string | null; launch: RefObject<DOMRect | null> }): ReactNode {
  const sent = useRef<HTMLLIElement>(null)
  const log = useRef<HTMLOListElement>(null)
  // A conversation that is already there when the view opens shows at its end at once; only new messages scroll smoothly.
  const first = useRef(true)
  useLayoutEffect(() => {
    log.current?.scrollTo({ top: log.current.scrollHeight, behavior: first.current ? 'auto' : 'smooth' })
    first.current = false
  }, [messages.length, pendingText])
  useLayoutEffect(() => {
    const from = launch.current
    const li = sent.current
    launch.current = null
    if (!from || !li || matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const to = li.getBoundingClientRect()
    li.animate([{ transform: `translate(${from.left - to.left}px,${from.top - to.top}px)` }, { transform: 'none' }], { duration: 280, easing: EASE_UI })
  }, [pendingText, launch])
  // One keyed list keeps the sent bubble mounted when the confirmed reply replaces the pending state.
  const rows = messages.map((message, index) => <li key={index} className={`intake-message ${message.role}`}>
    <span className="label">{message.role === 'user' ? 'You' : result?.model}</span>
    <p>{message.content}</p>
  </li>)
  if (result?.source) rows.push(<li key="source"><SourceFacts key={result.source.url} source={result.source} /></li>)
  if (pendingText !== null) rows.push(
    <li key={messages.length} ref={sent} className="intake-message user"><span className="label">You</span><p>{pendingText}</p></li>,
    <li key="thinking" className="intake-message assistant" role="status" aria-label="Reading sources and analyzing your task"><p className="typing">Thinking<span /><span /><span /></p></li>,
  )
  return <ol ref={log} className="intake-log" role="log" aria-label="Task analysis" aria-live="polite">{rows}</ol>
}
