import type { ReactNode } from 'react'
import { Loader2 } from 'lucide-react'
import type { BriefDraft, BriefDraftStep, Promotion } from '../api/types'
import { PROMOTIONS } from '../briefs/promotion'

const LABELS: Record<BriefDraftStep, string> = {
  market: 'Finding your audience',
  idea: 'Choosing a first post and budget',
  launch: 'Planning when to post',
  content: 'Writing your opening shot',
}

/** Show one current task, preserving the previous result and the exact retry boundary. */
export function BriefProgress({ draft, pending, error, onRetry, onSkip, onChoose }: {
  draft: BriefDraft | null; pending: boolean; error: string; onRetry(): void; onSkip(): void
  onChoose(promotion: Promotion): void
}): ReactNode {
  if (draft?.promotion === null) return <section className="brief-progress">
    <strong>What do you want to promote in this video?</strong>
    <div className="brief-choices">
      {(Object.keys(PROMOTIONS) as Promotion[]).filter(key => key !== 'track' || draft.source.title).map(key =>
        <button type="button" className="btn-ghost" key={key} disabled={pending} onClick={() => onChoose(key)}>
          {PROMOTIONS[key]}
        </button>)}
    </div>
    {error && <p className="err" role="alert">{error}</p>}
  </section>

  const search = draft?.research && !draft.research.code
  const metadataOnly = draft?.promotion === 'track' && !search && !draft.source.artistSources?.length
  const label = !draft ? 'Reading your link' : search ? 'Researching the artist' : LABELS[draft.next]
  const progress = draft ? (1 + draft.steps.indexOf(draft.next)) / (draft.steps.length + 1) : 0.06
  return <section className="brief-progress" aria-label="Brief progress">
    {draft && <strong>{PROMOTIONS[draft.promotion]} · {draft.source.title}</strong>}
    <div className="brief-progress-bar" aria-hidden><i style={{ width: progress * 100 + '%' }} /></div>
    {pending && <p role="status"><Loader2 size={16} className="cr-spin" aria-hidden /> {label}</p>}
    {metadataOnly && <p className="small muted">Using only {draft.source.provider} metadata for this brief.</p>}
    {draft?.parts.idea && <p>{draft.parts.idea.freeText}</p>}
    {error && <p className="err" role="alert">{error}</p>}
    <div className="brief-choices">
      {search && <button type="button" className="btn-ghost" onClick={onSkip}>Skip research</button>}
      {!pending && draft && <button type="button" className="btn-ghost" onClick={onRetry}>Try again</button>}
    </div>
  </section>
}
