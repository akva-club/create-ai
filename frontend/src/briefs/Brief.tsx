import type { ReactNode } from 'react'
import { isMusic } from './promotion'
import { strategy } from '../creators/budget/planner'
import type { Budget, BriefRevision, Promotion, ReleaseBrief, SourceObservation } from '../api/types'
import { euro, shortDate } from '../common/format'

const heading: Record<Promotion, string> = {
  track: 'Get people listening', blog: 'Give people a reason to follow',
  news: 'Bring viewers back for updates', education: 'Teach one useful skill', other: 'Your first post',
}

/** Lead with one concrete idea. Keep the assumptions and sources available on demand. */
export default function Brief({ brief, source, budget }: {
  brief: ReleaseBrief | BriefRevision
  source?: SourceObservation | null
  budget?: Budget | null
}): ReactNode {
  const actions = brief.actions
  const estimate = !budget?.plan && brief.estimate
  const markets = brief.targetCountries.length
  return <section className="brief" aria-label="Campaign brief">
    <h2 className="label">{heading[brief.promotion ?? 'track']}</h2>
    <p className="brief-angle">{brief.freeText}</p>
    <details className="brief-details">
      <summary>
        <span>{budget?.plan ? 'Budget' : 'Estimated budget'}</span>
        <strong>{brief.budgetMinor ? euro(brief.budgetMinor) : 'No spend'}</strong>
      </summary>
      <div className="brief-budget">
        {brief.reserveBps > 0 && <span>{brief.reserveBps / 100}% reserve</span>}
        {estimate && <>
          <p>{estimate.rationale}</p>
          <dl className="estimate-lines small">
            <div><dt>{estimate.postsPerMarket} {estimate.postsPerMarket === 1 ? 'post' : 'posts'} × {markets} {markets === 1 ? 'market' : 'markets'} × {euro(estimate.postCapMinor)} cap</dt>
              <dd>{euro(estimate.postsPerMarket * markets * estimate.postCapMinor)}</dd></div>
            <div><dt>Production</dt><dd>{euro(estimate.productionMinor)}</dd></div>
            <div><dt>Spark Ads</dt><dd>{euro(estimate.promotionMinor)}</dd></div>
            <div><dt>Reserve</dt><dd>{euro(Math.ceil(brief.budgetMinor * brief.reserveBps / 10000))}</dd></div>
          </dl>
        </>}
        {budget?.plan
          ? <p>{budget.budgetMinor === budget.reserveMinor ? 'Organic launch' : strategy(budget.plan)} · {euro(budget.remainingMinor)} remaining{budget.unknownRates ? ' before missing quotes' : ''}</p>
          : actions && <p>{actions.budget}</p>}
      </div>
    </details>
    <details className="brief-details">
      <summary>Plan and sources</summary>
      {actions && <dl className="brief-sum">
        <div><dt>Creators</dt><dd>{actions.creators}</dd></div>
        <div><dt>Content plan</dt><dd>{actions.plan}</dd></div>
        <div><dt>Video</dt><dd>{actions.video}</dd></div>
        <div><dt>Marketing</dt><dd>{actions.marketing}</dd></div>
      </dl>}
      <dl className="brief-sum brief-targets">
        <div><dt>{!isMusic(brief) ? 'Topic' : 'Direction'}</dt><dd>{brief.genre} · {brief.keywords.join(', ')}</dd></div>
        <div><dt>{actions ? 'Test markets' : 'Markets'}</dt><dd>{[...brief.targetCountries, brief.targetRegion].filter(Boolean).join(', ')}</dd></div>
        <div><dt>Languages</dt><dd>{brief.languages.join(', ')}</dd></div>
        <div><dt>Start</dt><dd>{shortDate(brief.startDate)}</dd></div>
      </dl>
      {!!source?.artistSources?.length && <details className="brief-source">
        <summary>Artist research · {source.artistSources.length} {source.artistSources.length === 1 ? 'source' : 'sources'}</summary>
        {source.artistSources.map((page) => <article key={page.url} className="small">
          <a href={page.url} target="_blank" rel="noreferrer">{page.title || new URL(page.url).hostname}</a> · {shortDate(page.observedAt)}
          <p>{page.excerpt}</p>
        </article>)}
      </details>}
      {source && <details className="brief-source">
        <summary>Source · {source.provider}</summary>
        <dl className="brief-sum">
          {source.handle && <div><dt>Account</dt><dd>@{source.handle}</dd></div>}
          {source.bio && <div><dt>Bio</dt><dd>{source.bio}</dd></div>}
          {source.followerCount && <div><dt>Followers</dt><dd>{source.followerCount}</dd></div>}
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
    </details>
  </section>
}
