import type { ReactNode } from 'react'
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
  if (!draft && !pending && !error) return null
  if (draft?.promotion === null) return <section className="brief-progress">
    <strong>What do you want to promote in this video?</strong>
    <div className="brief-choices">
      {(Object.keys(PROMOTIONS) as Promotion[]).filter(key => key !== 'track' || draft.source.title).map(key =>
        <button type="button" key={key} disabled={pending} onClick={() => onChoose(key)}>
          {PROMOTIONS[key]}
        </button>)}
    </div>
    {pending && <div className="request-line" aria-hidden />}
    {error && <p className="err" role="alert">{error}</p>}
  </section>

  const search = draft?.research && !draft.research.code
  const waiting = draft?.waiting === 'lyrics'
  // An uploaded song without an artist is looked up by title, then by a line it sings.
  const unknown = draft?.source.provider === 'Upload' && !draft.source.artist
  const metadataOnly = draft?.promotion === 'track' && !search && !waiting && !draft.source.artistSources?.length &&
    !draft.source.lyricsSummary
  const label = !draft ? 'Reading your link' : waiting ? 'Transcribing the song to recognize it'
    : search ? (unknown ? 'Searching the web for this song' : 'Researching the artist') : LABELS[draft.next]
  return <section className="brief-progress" aria-label="Brief progress">
    {draft && <strong>{PROMOTIONS[draft.promotion]} · {draft.source.title}</strong>}
    {metadataOnly && <p className="small muted">
      {draft.source.provider === 'Upload' ? 'Using only the file name and tags for this brief.' : `Using only ${draft.source.provider} metadata for this brief.`}
    </p>}
    {draft?.source.lyricsSummary && !draft.source.artist && <p className="small muted">Song not recognized. Briefing from its lyrics: {draft.source.lyricsSummary}</p>}
    {draft?.parts.idea && <p>{draft.parts.idea.freeText}</p>}
    <div className="brief-choices">
      {pending && <p role="status">{label}…</p>}
      {error && <p className="err" role="alert">{error}</p>}
      {(search || waiting) && <button type="button" onClick={onSkip}>{waiting ? 'Skip recognition' : 'Skip research'}</button>}
      {!pending && draft && <button type="button" onClick={onRetry}>Try again</button>}
    </div>
    {pending && <div className="request-line" aria-hidden />}
  </section>
}
