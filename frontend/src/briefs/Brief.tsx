import type { ReactNode } from 'react'
import { strategy } from '../creators/budget/planner'
import type { Budget, BriefRevision, ReleaseBrief, SourceObservation } from '../api/types'
import { euro, shortDate } from '../common/format'

/** Present the suggested campaign and distinguish observed track facts from planning choices. */
export default function Brief({ brief, source, budget }: {
  brief: ReleaseBrief | BriefRevision
  source?: SourceObservation | null
  budget?: Budget | null
}): ReactNode {
  const actions = brief.actions
  return <section className="brief" aria-label="Campaign brief">
    <h2 className="label">{actions ? 'Proposed campaign' : 'Campaign brief'}</h2>
    <p className="brief-angle">{brief.freeText}</p>
    <div className="brief-budget">
      <span className="label">{budget?.plan ? 'Campaign budget' : actions ? 'Estimated budget' : 'Budget'}</span>
      <strong>{euro(brief.budgetMinor)}</strong>
      <span className="muted small">{brief.reserveBps / 100}% reserve</span>
      {budget?.plan
        ? <p>{budget.budgetMinor === budget.reserveMinor ? 'Organic launch' : strategy(budget.plan)} · {euro(budget.remainingMinor)} remaining{budget.unknownRates ? ' before missing quotes' : ''}</p>
        : actions && <p>{actions.budget}</p>}
    </div>
    {actions && <dl className="brief-sum">
      <div><dt>Creators</dt><dd>{actions.creators}</dd></div>
      <div><dt>Content plan</dt><dd>{actions.plan}</dd></div>
      <div><dt>Video</dt><dd>{actions.video}</dd></div>
      <div><dt>Marketing</dt><dd>{actions.marketing}</dd></div>
    </dl>}
    <dl className="brief-sum brief-targets">
      <div><dt>Direction</dt><dd>{brief.genre} · {brief.keywords.join(', ')}</dd></div>
      <div><dt>{actions ? 'Test markets' : 'Markets'}</dt><dd>{[...brief.targetCountries, brief.targetRegion].filter(Boolean).join(', ')}</dd></div>
      <div><dt>Languages</dt><dd>{brief.languages.join(', ')}</dd></div>
      <div><dt>Start</dt><dd>{shortDate(brief.startDate)}</dd></div>
    </dl>
    {source && <details className="brief-source">
      <summary>Track metadata · {source.provider}</summary>
      <dl className="brief-sum">
        {source.artist && <div><dt>{source.artistRole === 'performer' ? 'Performer' : source.artistRole === 'uploader' ? 'Uploader' : 'Source author'}</dt><dd>{source.artist}</dd></div>}
        {source.genre && <div><dt>Genre</dt><dd>{source.genre}</dd></div>}
        {source.album && <div><dt>Album</dt><dd>{source.album}</dd></div>}
        {source.releaseDate && <div><dt>Released</dt><dd>{source.releaseDate}</dd></div>}
        {source.durationMs != null && <div><dt>{source.trackId ? 'Clip length' : 'Duration'}</dt><dd>{source.durationMs / 1000} seconds</dd></div>}
        {source.description && <div><dt>Description</dt><dd>{source.description}</dd></div>}
        {source.trackId && <div><dt>Sound ID</dt><dd>{source.trackId}</dd></div>}
      </dl>
      <p className="small"><a href={source.url} target="_blank" rel="noreferrer">Open source</a> · {shortDate(source.retrievedAt)}</p>
    </details>}
  </section>
}
