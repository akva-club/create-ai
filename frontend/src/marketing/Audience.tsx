import { useState, type ReactNode } from 'react'
import { ArrowUpRight, Clapperboard, Globe, Languages, Quote, UsersRound } from 'lucide-react'
import type { MarketingStrategy, Opportunity, Project, TrendSearch } from '../api/types'
import { CountryFlag } from '../common/CountryFlag'
import { countryName, shortDate } from '../common/format'
import tiktok from '../common/tiktok.svg'
import { Button, Section } from '../common/ui'
import AudienceCountries from '../creators/AudienceCountries'
import { CopyText, Generate, ResearchLinks, type EvidenceNavigation, type WorkspaceProps } from './controls'
import { audienceSamples, captionTags, postCount, type AudienceSample } from './insights'
import { TrendGrid } from './TrendGrid'
import './audience.css'

interface AudienceProps extends WorkspaceProps, EvidenceNavigation {
  openTrends(source: TrendSearch['source']): void
}

/** Pair each suggested audience with its channel, motivation and reusable opening line. */
function Segment({ audience }: { audience: MarketingStrategy['audiences'][number] }): ReactNode {
  return <article className="mk-segment">
    <div className="mk-channel">
      {/^tiktok\b/i.test(audience.channel) ? <img src={tiktok} width="17" height="18" alt="" /> : <Clapperboard size={18} aria-hidden />}
      {audience.channel}
    </div>
    <h3>{audience.listeners}</h3>
    <p>{audience.motivation}</p>
    <div className="mk-hook">
      <Quote size={17} aria-hidden />
      <p dir="auto">{audience.hook}</p>
      <CopyText text={audience.hook} />
    </div>
  </article>
}

/** Keep public campaign excerpts separate from suggested audiences. */
function Comparisons({ pages }: { pages: Opportunity[] }): ReactNode {
  const comparisons = pages.filter(page => page.tactics.length)
  if (!comparisons.length) return null
  const labels = [...new Set(comparisons.flatMap(page => page.tactics.map(tactic => tactic.label)))]
  return <Section title="Campaign comparisons">
    <p className="cr-small">Terms mentioned on inspected public pages. Read the excerpts to check how each tactic was used.</p>
    <div className="cr-filters">{labels.map(label => <span key={label}>
      {label} · {comparisons.filter(page => page.tactics.some(tactic => tactic.label === label)).length}/{comparisons.length} pages
    </span>)}</div>
    <div className="cr-grid">{comparisons.map(page => <article key={page.captureId} className="cr-card">
      <a href={page.url} target="_blank" rel="noreferrer">{page.title}</a>
      <span className="cr-small">{page.channel} · {shortDate(page.observedAt)}</span>
      {page.tactics.map(tactic => <details key={tactic.label}><summary>{tactic.label}</summary>
        <p className="mk-quote">{tactic.excerpt}</p></details>)}
    </article>)}</div>
  </Section>
}

/** Only show estimates for creators matched against the active brief. */
function CreatorAudiences({ project }: { project: Project }): ReactNode {
  const profiles = new Map(project.searches.filter(search => search.briefRevisionId === project.brief?.id)
    .flatMap(run => run.matches.map(match => [match.creatorId, match.profile.handle] as const)))
  const observations = project.audiences.filter(row => profiles.has(row.creatorId)).slice(0, 6)
  if (!observations.length) return null
  return <details className="mk-observations">
    <summary className="dr-h">Creator audiences ({observations.length})</summary>
    <p className="cr-small">Estimated country shares for matched creators only.</p>
    <div className="cr-grid">{observations.map(row => <article key={row.creatorId} className="cr-card">
      <strong>@{profiles.get(row.creatorId)}</strong>
      <AudienceCountries countries={row.countries} />
      <span className="cr-small">{shortDate(row.provenance.retrievedAt)}{row.provenance.isStale && ' · Stale'}</span>
    </article>)}</div>
  </details>
}

const sources = { topic: 'Topic', feed: 'Feed', video: 'Video', creators: 'Creators' }

/** Scope the filter and the player's next/previous list to one saved sample. */
function Gallery({ sample, openTrends }: Pick<AudienceProps, 'openTrends'> & { sample: AudienceSample }): ReactNode {
  const [tag, setTag] = useState('')
  const { tags, videos, source } = sample
  const visible = tag ? videos.filter(video => captionTags(video.caption).has(tag)) : videos
  const order = source === 'feed' ? 'TikTok feed order' : source === 'topic' ? 'Most liked first' : 'Most viewed first'
  return <>
    <div className="cr-run mk-sample-info">
      <div className="cr-run">
        <strong>{sample.title}</strong>
        {(source === 'topic' || source === 'feed') && <Button onClick={() => openTrends(source)}>
          {source === 'feed' ? 'View feed' : 'View topic'} <ArrowUpRight size={14} aria-hidden />
        </Button>}
      </div>
      <span className="cr-small" role="status">
        {tag && visible.length + ' of '}{postCount(videos.length)} · {shortDate(sample.date)} · ScrapeCreators
        {videos.length > 0 && ' · ' + order}
      </span>
    </div>
    {tags.length > 0 && <div className="mk-tags" role="group" aria-label="Filter by hashtag">
      <button type="button" aria-pressed={!tag} onClick={() => setTag('')}>All</button>
      {tags.map(([name, count]) => <button key={name} type="button" aria-pressed={name === tag}
        onClick={() => setTag(tag === name ? '' : name)}>{name} <span>{count}</span></button>)}
    </div>}
    {videos.length ? <TrendGrid videos={visible} /> : <p className="muted">No posts available in this sample.</p>}
    {tags.length > 0 && <p className="cr-small">Hashtag counts cover this sample only and cannot establish a market trend.</p>}
  </>
}

/** Switch between saved sources locally and open the matching trends view on request. */
function SavedVideos({ samples, navigate, openTrends }: Pick<AudienceProps, 'navigate' | 'openTrends'> & {
  samples: AudienceSample[]
}): ReactNode {
  const [source, setSource] = useState<AudienceSample['source'] | null>(null)
  const sample = samples.find(item => item.source === source) ?? samples.find(item => item.videos.length) ?? samples[0]
  return <section className="cr mk-evidence" aria-label="Saved TikTok videos">
    <div className="cr-run mk-evidence-head">
      <h2 className="dr-h"><img src={tiktok} alt="" width="21" height="23" />Saved TikTok videos</h2>
      {samples.length > 1 && <div role="group" aria-label="Video source" className="mk-sources">
        {samples.map(item => <button type="button" key={item.source} aria-pressed={sample.source === item.source}
          onClick={() => setSource(item.source)}>{sources[item.source]} <span>{item.videos.length}</span></button>)}
      </div>}
    </div>
    {sample ? <Gallery key={sample.source + sample.date} sample={sample} openTrends={openTrends} /> :
      <p className="muted">No videos saved for this brief. Explore a topic or run a search in Video or Creators.</p>}
    <div className="cr-run">
      <Button variant="primary" onClick={() => openTrends('topic')}>Explore TikTok trends <ArrowUpRight size={14} aria-hidden /></Button>
      <ResearchLinks navigate={navigate} />
    </div>
  </section>
}

/** Show the plan's audience ideas above the evidence available for the same brief. */
export function Audience(props: AudienceProps): ReactNode {
  const { project, data } = props
  const plan = data.plan?.strategy
  const brief = project.brief!
  return <>
    <section className="mk-audience" aria-label="Who might be interested">
      <header className="mk-position">
        <h2 className="label"><UsersRound size={16} aria-hidden />Who might be interested</h2>
        <p>{plan?.geography ?? 'Create a plan to see audience ideas and opening lines for each channel.'}</p>
        <div className="mk-regions">
          {brief.targetCountries.map(code => <span key={code}>
            <CountryFlag code={code} />{countryName(code)}
          </span>)}
          {brief.languages.length > 0 && <span><Languages size={16} aria-hidden />{brief.languages.join(', ')}</span>}
        </div>
        <Globe className="mk-target" strokeWidth={0.75} aria-hidden />
      </header>
      {plan ? <div className="mk-segments">{plan.audiences.map(audience =>
        <Segment key={audience.listeners} audience={audience} />)}</div> : <Generate {...props} />}
    </section>
    <Comparisons pages={data.opportunities} />
    <CreatorAudiences project={project} />
    <SavedVideos samples={audienceSamples(project, data.trends)} navigate={props.navigate} openTrends={props.openTrends} />
  </>
}
