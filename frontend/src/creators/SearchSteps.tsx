import { Check, Loader2 } from 'lucide-react'
import type { SearchProgress } from '../api/types'

type StepState = 'done' | 'active' | 'pending'

interface Step {
  label: string
  state: StepState
  count?: string
}

/** Ordered steps of a running search from its server counters; before the first reading, the search step is active. */
function steps(query: string, p: SearchProgress | null): Step[] {
  const stage = p?.stage ?? 'SEARCH'
  const of = (n: number) => (p && stage !== 'SEARCH' ? `${n}/${p.candidates}` : undefined)
  // started: a candidate's videos are read only after its profile, so that step waits for the first profile.
  const enrich = (n: number, started: boolean): StepState =>
    stage === 'REFERENCES' || (p && stage === 'ENRICH' && n >= p.candidates) ? 'done' : stage === 'ENRICH' && started ? 'active' : 'pending'
  return [
    { label: `Search TikTok for “${query}”`, state: stage === 'SEARCH' ? 'active' : 'done', count: p && stage !== 'SEARCH' ? `${p.candidates} found` : undefined },
    { label: 'Read creator profiles', state: enrich(p?.profiles ?? 0, true), count: of(p?.profiles ?? 0) },
    { label: 'Read recent videos and score fit', state: enrich(p?.enriched ?? 0, (p?.profiles ?? 0) > 0), count: of(p?.enriched ?? 0) },
    { label: 'Find reference videos', state: stage === 'REFERENCES' ? 'active' : 'pending' },
  ]
}

/** Live view of a creator search: steps, counters, credits spent so far and elapsed time. */
export default function SearchSteps({ query, progress, now }: { query: string; progress: SearchProgress | null; now: number }) {
  const list = steps(progress?.query ?? query, progress)
  const done = list.filter((s) => s.state === 'done').length
  const seconds = progress ? Math.max(0, Math.round((now - Date.parse(progress.startedAt)) / 1000)) : 0
  return (
    <section className="cr-progress" role="status" aria-live="polite" aria-label="Search progress">
      <div className="cr-progress-bar" aria-hidden>
        <i style={{ width: `${Math.round(((done + 0.5) / list.length) * 100)}%` }} />
      </div>
      <ol>
        {list.map((s) => (
          <li key={s.label} data-state={s.state}>
            <span className="cr-step-icon" aria-hidden>
              {s.state === 'done' ? <Check size={13} /> : s.state === 'active' ? <Loader2 size={13} className="cr-spin" /> : null}
            </span>
            <span>{s.label}</span>
            {s.count && <span className="cr-step-count">{s.count}</span>}
            <span className="sr-only">{s.state === 'done' ? 'done' : s.state === 'active' ? 'in progress' : 'waiting'}</span>
          </li>
        ))}
      </ol>
      <p className="cr-small">
        {progress ? `${progress.creditsCharged} ${progress.creditsCharged === 1 ? 'credit' : 'credits'} spent so far · ${seconds} s` : 'Starting…'}
      </p>
    </section>
  )
}
