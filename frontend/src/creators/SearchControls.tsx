import { useRef, useState, type ReactNode } from 'react'
import { Search, SlidersHorizontal, Sparkles, X } from 'lucide-react'
import type { CreatorFiltersInput } from '../api/types'
import { Button, ErrorText } from '../common/ui'
import { COST } from '../integrations/costs'
import { splitTopics } from './results'

interface Props {
  query: string
  busy: string | null
  watching: boolean
  disabled: boolean
  hasHistory: boolean
  markets: string[]
  onChange(query: string): void
  onSuggest(): void
  onSearch(topics: string, filters: CreatorFiltersInput): void
}

const limits = [
  ['activeDays', 'Last post within (days)', 1, 30, 14],
  ['minPosts', 'Posts in 30 days', 1, 10, 3],
  ['minFollowers', 'Min. followers', 0, 1_000_000_000, 1000],
  ['minViews', 'Min. median views', 0, 1_000_000_000, 500],
  ['minErPercent', 'Min. engagement (%)', 0, 100, 2],
] as const

/** Keep search costs visible and require an explicit click after editing topics or limits. */
export default function SearchControls({ query, busy, watching, disabled, hasHistory, markets, onChange, onSuggest, onSearch }: Props): ReactNode {
  const [expanded, setExpanded] = useState(false)
  const [skip, setSkip] = useState(true)
  const [editing, setEditing] = useState(!query)
  const input = useRef<HTMLInputElement>(null)
  const topics = splitTopics(query)
  const longTopic = topics.some(t => t.split(' ').length > 5)
  const locked = !!busy || watching
  const cost = expanded ? COST.expandedSearch : COST.search
  const duplicate = new Set(topics.map(t => t.normalize('NFKC').toLowerCase())).size !== topics.length
  const error = duplicate ? 'Use distinct video topics.' : topics.length > 4 ? 'Choose up to four topics.' : topics.join(', ').length > 200 ? 'Keep topics within 200 characters.' : null

  /** Convert validated browser form values to numeric API fields. */
  function submit(form: HTMLFormElement): void {
    if (locked || disabled || error || !topics.length) return
    const values = new FormData(form)
    onChange(topics.join(', '))
    setEditing(false)
    onSearch(topics.join(', '), {
      activeDays: Number(values.get('activeDays')), minPosts: Number(values.get('minPosts')),
      minFollowers: Number(values.get('minFollowers')), minViews: Number(values.get('minViews')),
      minErPercent: Number(values.get('minErPercent')), expanded, excludeSeen: skip && hasHistory,
    })
  }

  return <form className="cr-controls" onSubmit={event => { event.preventDefault(); submit(event.currentTarget) }}>
    <div className="cr-control-head">
      <label htmlFor="cr-q">Video topics <span>{topics.length}/4</span></label>
      <Button icon={<Sparkles size={15} />} busy={busy === 'suggest' && 'Suggesting…'} disabled={locked}
        onClick={() => { setEditing(false); onSuggest() }}>
        {longTopic ? 'Shorten with AI' : topics.length ? 'Try new topics with AI' : 'Suggest topics with AI'}
      </Button>
    </div>
    <div className="cr-query">
      <div className="cr-topics">
        {!editing && topics.map((topic, index) => <span className="cr-topic" key={index}>
          <button type="button" disabled={locked} onClick={() => { setEditing(true); input.current?.focus() }}>{topic}</button>
          <button type="button" disabled={locked} aria-label={`Remove ${topic}`}
            onClick={() => onChange(topics.filter((_, n) => n !== index).join(', '))}><X size={14} /></button>
        </span>)}
        <input id="cr-q" ref={input} value={editing ? query : ''} disabled={locked} maxLength={200}
          aria-describedby="cr-topic-help" autoComplete="off"
          placeholder={!editing && topics.length ? 'Edit' : 'e.g. night drive POV, city lights, cinematic edits'}
          onFocus={() => setEditing(true)} onBlur={e => { if (e.relatedTarget !== e.currentTarget.form?.querySelector('button[type="submit"]')) setEditing(false) }}
          onChange={event => onChange(event.target.value)}
          onKeyDown={event => { if (event.key === 'Enter') { event.preventDefault(); event.currentTarget.blur() } }} />
      </div>
      <Button type="submit" variant="primary" icon={<Search size={16} />} disabled={locked || disabled || !topics.length || !!error}>
        {busy === 'search' || watching ? 'Searching…' : `${skip && hasHistory ? 'Find more' : 'Find creators'} · up to ${cost} credits`}
      </Button>
    </div>
    <ErrorText>{error}</ErrorText>
    <p className="cr-small" id="cr-topic-help">{longTopic
      ? 'Try shorter phrases describing the videos you want. AI can suggest topics before you spend credits.'
      : 'Separate topics with commas. AI suggestions won’t start a paid search.'}</p>
    <div className="cr-settings">
      <details className="cr-limits" onInvalidCapture={event => { event.currentTarget.open = true }}>
        <summary><SlidersHorizontal size={15} /> Activity &amp; reach</summary>
        <div className="cr-thresholds">
          {limits.map(([key, label, min, max, initial]) => <label key={key}>{label}
            <input name={key} type="number" min={min} max={max} step={key === 'minErPercent' ? 0.1 : 1}
              defaultValue={initial} required disabled={locked} />
          </label>)}
          <small>Only active, public creators qualify. Engagement needs three posts with complete stats. Set a follower, view or engagement minimum to zero to skip it.</small>
          {markets.length > 0 && <small>Target markets · {markets.join(', ')}. Check audience countries separately on each profile.</small>}
        </div>
      </details>
      {hasHistory && <label><input type="checkbox" checked={skip} onChange={e => setSkip(e.target.checked)} disabled={locked} /> Skip previously checked creators</label>}
      <label><input type="checkbox" checked={expanded} onChange={e => setExpanded(e.target.checked)} disabled={locked} /> Extended search · up to {COST.expandedSearch} credits</label>
    </div>
  </form>
}
