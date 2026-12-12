import { useEffect, useState, type ReactNode } from 'react'
import { Check, Loader2, RotateCcw, X } from 'lucide-react'
import type { BriefDraft, BriefDraftParts, BriefDraftStep } from '../api/types'
import { euro } from '../common/format'

type StepState = 'done' | 'active' | 'failed' | 'waiting'

interface Row {
  key: 'source' | BriefDraftStep
  label: string
  state: StepState
  detail: ReactNode
}

const LABELS: Record<BriefDraftStep, string> = {
  market: 'Audience and markets',
  idea: 'Idea and budget',
  launch: 'Creators, posting plan and spending',
  content: 'Opening shot and marketing test',
}

/** What a finished step proposed, in the words the brief cards will use. */
function detail(step: BriefDraftStep, parts: BriefDraftParts): ReactNode {
  if (step === 'market' && parts.market) {
    const m = parts.market
    return <>
      <span className="brief-tags">{[m.genre, ...m.keywords].map((tag) => <i key={tag}>{tag}</i>)}</span>
      <span>{m.languages.join(', ')} · {m.targetCountries.join(', ')}{m.targetRegion && ` · ${m.targetRegion}`}</span>
    </>
  }
  if (step === 'idea' && parts.idea) {
    return <>
      <span>{parts.idea.freeText}</span>
      <span className="muted">Pilot {euro(parts.idea.budgetMinor)}, reserve {parts.idea.reserveBps / 100}%</span>
    </>
  }
  if (step === 'launch' && parts.launch) return <ul>{[parts.launch.creators, parts.launch.plan, parts.launch.budget].map((t) => <li key={t}>{t}</li>)}</ul>
  if (step === 'content' && parts.content) return <ul>{[parts.content.video, parts.content.marketing].map((t) => <li key={t}>{t}</li>)}</ul>
  return null
}

/** Rows from the draft: the track first, then each model step with what it produced. */
function rows(draft: BriefDraft | null, pending: boolean): Row[] {
  const live: StepState = pending ? 'active' : 'failed'
  const source = draft?.source
  return [
    {
      key: 'source', label: source ? `Read “${source.title}”` : 'Read the track', state: draft ? 'done' : live,
      detail: source && [source.artist, source.provider].filter(Boolean).join(' · '),
    },
    ...(draft?.steps ?? (['market', 'idea', 'launch', 'content'] as BriefDraftStep[])).map((step): Row => ({
      key: step,
      label: LABELS[step],
      state: draft?.parts[step] ? 'done' : draft?.next === step ? live : 'waiting',
      detail: draft ? detail(step, draft.parts) : null,
    })),
  ]
}

/** Live view of a track brief built step by step; a failed step can be retried on its own. */
export function BriefProgress({ draft, pending, error, onRetry }: { draft: BriefDraft | null; pending: boolean; error: string; onRetry(): void }): ReactNode {
  const list = rows(draft, pending)
  const done = list.filter((row) => row.state === 'done').length
  const [started, setStarted] = useState(Date.now)
  const [now, setNow] = useState(Date.now)
  const active = list.find((row) => row.state === 'active')?.key
  // Each step has its own clock: the model gets at most a minute per step.
  useEffect(() => { setStarted(Date.now()); setNow(Date.now()) }, [active])
  useEffect(() => {
    if (!pending) return
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [pending])

  return (
    <section className="brief-progress" aria-label="Brief progress">
      <div className="brief-progress-bar" aria-hidden><i style={{ width: `${Math.round(((done + (pending ? 0.5 : 0)) / list.length) * 100)}%` }} /></div>
      <ol role="status" aria-live="polite">
        {list.map((row) => (
          <li key={row.key} data-state={row.state}>
            <span className="brief-step-icon" aria-hidden>
              {row.state === 'done' ? <Check size={12} /> : row.state === 'active' ? <Loader2 size={12} className="cr-spin" /> : row.state === 'failed' ? <X size={12} /> : null}
            </span>
            <div>
              <p>
                <b>{row.label}</b>
                {row.state === 'active' && <span className="brief-step-time">{Math.max(0, Math.round((now - started) / 1000))} s</span>}
                <span className="sr-only">{{ done: 'done', active: 'in progress', failed: 'failed', waiting: 'waiting' }[row.state]}</span>
              </p>
              {row.state === 'done' && row.detail && <div className="brief-step-detail">{row.detail}</div>}
            </div>
          </li>
        ))}
      </ol>
      {error && <p className="err" role="alert">{error}</p>}
      {!pending && draft && <button type="button" className="btn-ghost brief-retry" onClick={onRetry}><RotateCcw size={14} /> Retry this step</button>}
    </section>
  )
}
