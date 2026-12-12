import { useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from 'react'
import { Pause, Play } from 'lucide-react'
import type { IntakeMessage, IntakeResponse, SourceObservation } from '../api/types'
import { parseMusicLink } from '../uploads/musicLink'
import { CHAT_MOVE } from '../board/engine'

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
 * `failure` explains why the pending message got no reply: it replaces the thinking row under that message.
 */
export function IntakeAnalysis({ messages, result, pendingText, failure, launch }: { messages: IntakeMessage[]; result: IntakeResponse | null; pendingText: string | null; failure: string; launch: RefObject<DOMRect | null> }): ReactNode {
  const sent = useRef<HTMLLIElement>(null)
  const log = useRef<HTMLOListElement>(null)
  // A conversation that is already there when the view opens shows at its end at once; only new messages scroll smoothly.
  const first = useRef(true)
  useLayoutEffect(() => {
    log.current?.scrollTo({ top: log.current.scrollHeight, behavior: first.current ? 'auto' : 'smooth' })
    first.current = false
  }, [messages.length, pendingText, failure])
  useLayoutEffect(() => {
    const from = launch.current
    const li = sent.current
    launch.current = null
    if (!from || !li || matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const to = li.getBoundingClientRect()
    li.animate([{ transform: `translate(${from.left - to.left}px,${from.top - to.top}px)` }, { transform: 'none' }], CHAT_MOVE)
  }, [pendingText, launch])
  // Rows the view opens with just show (.settled, brief.css); later ones pop in.
  const atOpen = useRef({ messages: messages.length, source: !!result?.source })
  const settled = (old: boolean) => (old ? ' settled' : '')
  // One keyed list keeps the sent bubble mounted when the confirmed reply replaces the pending state.
  const rows = messages.map((message, index) => <li key={index} className={`msg ${message.role === 'user' ? 'me' : 'ai'}${settled(index < atOpen.current.messages)}`}>{message.content}</li>)
  if (result?.source) rows.push(<li key="source" className={`msg ai pick${settled(atOpen.current.source)}`}><SourceFacts key={result.source.url} source={result.source} /></li>)
  if (pendingText !== null) rows.push(
    <li key={messages.length} ref={sent} className="msg me">{pendingText}</li>,
    failure
      ? <li key="failure" className="msg ai failed" role="alert">{failure}</li>
      : <li key="thinking" className="msg ai typing" role="status" aria-label="Reading sources and analyzing your task">Thinking<span /><span /><span /></li>,
  )
  return <ol ref={log} className="chat-log" role="log" aria-label="Task analysis" aria-live="polite">{rows}</ol>
}
