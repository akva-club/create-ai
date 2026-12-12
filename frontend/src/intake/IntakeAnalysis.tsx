import { useState, type ReactNode } from 'react'
import { Pause, Play } from 'lucide-react'
import type { IntakeMessage, IntakeResponse, SourceObservation } from '../api/types'
import { parseMusicLink } from '../uploads/musicLink'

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

/** Render the confirmed conversation and real source data without interpreting model text as HTML. */
export function IntakeAnalysis({ messages, result, pendingText }: { messages: IntakeMessage[]; result: IntakeResponse | null; pendingText: string | null }): ReactNode {
  return <ol className="intake-log" role="log" aria-label="Task analysis" aria-live="polite">
    {messages.map((message, index) => <li key={index} className={`intake-message ${message.role}`}>
      <span className="label">{message.role === 'user' ? 'You' : result?.model}</span>
      <p>{message.content}</p>
    </li>)}
    {result?.source && <li><SourceFacts key={result.source.url} source={result.source} /></li>}
    {pendingText !== null && <>
      <li className="intake-message user"><span className="label">You</span><p>{pendingText}</p></li>
      <li className="intake-message assistant" role="status">Reading sources and analyzing your task…</li>
    </>}
  </ol>
}
