import { useState, type ReactNode } from 'react'
import { ExternalLink, Search, TrendingUp } from 'lucide-react'
import type { MarketingTrend, TrendSearch, TrendVideo } from '../api/types'
import { compact, shortDate, shortDateTime } from '../common/format'
import { Badge, Button, Field, Section } from '../common/ui'
import { COST } from '../integrations/costs'
import { ResearchLinks, type EvidenceNavigation, type WorkspaceProps } from './controls'
import { postCount, trendLabel, trendSample } from './insights'

/** Present a direct TikTok reference with exact counters kept distinct from missing data. */
function Post({ video }: { video: TrendVideo }): ReactNode {
  return <a className="mk-post" href={video.url} target="_blank" rel="noreferrer">
    <span dir="auto">{video.caption.slice(0, 140) || 'View TikTok post'}</span>
    <ExternalLink size={15} aria-hidden="true" />
    <span className="cr-small">{compact(video.likes)} likes · {compact(video.views)} views
      {video.publishedAt && ' · ' + shortDate(video.publishedAt)}</span>
  </a>
}

/** Filter only the saved feed in the browser. Label each sample by its original request. */
function Results({ row, navigate }: EvidenceNavigation & { row: MarketingTrend }): ReactNode {
  const [filter, setFilter] = useState('')
  const { videos, tags } = trendSample(row.videos, row.search.source, filter)
  const feed = row.search.source === 'feed'
  return <Section title="Saved sample">
    <div className="cr-run">
      <strong>{trendLabel(row.search)}</strong>
      {row.cached && <Badge>Cached</Badge>}
      <span className="cr-small">{shortDateTime(row.retrievedAt)} · {row.creditsCharged} {row.creditsCharged === 1 ? 'credit' : 'credits'}</span>
    </div>
    {feed && row.videos.length > 0 && <Field label="Filter these posts">
      <input type="search" value={filter} onChange={event => setFilter(event.target.value)} maxLength={180} placeholder="Enter a topic" />
    </Field>}
    {videos.length > 0 ? <>
      <p className="cr-small" role="status">{filter.trim() && videos.length + ' of '}{postCount(row.videos.length)} · {feed ? 'TikTok feed order' : 'Most liked first'}</p>
      {tags.length > 0 ? <>
        <div className="cr-filters">{tags.map(([tag, count]) => <span key={tag}>{tag} · {count} posts</span>)}</div>
        <p className="cr-small">Hashtags repeated in these posts. This sample alone cannot show growth.</p>
      </> : <p className="muted">No hashtags repeat in this sample.</p>}
      <div>{videos.slice(0, 3).map(video => <Post key={video.providerVideoId} video={video} />)}</div>
      {videos.length > 3 && <details>
        <summary>More posts ({videos.length - 3})</summary>
        {videos.slice(3).map(video => <Post key={video.providerVideoId} video={video} />)}
      </details>}
    </> : <p className="muted" role="status">{filter.trim()
      ? 'No matching captions. Clear the filter or search by topic.'
      : feed ? 'TikTok returned no posts for this feed.' : 'No posts in this window. Try another topic or a longer period.'}</p>}
    {(videos.length < 3 || !tags.length) && <div className="cr-run"><ResearchLinks navigate={navigate} /></div>}
  </Section>
}

interface TrendProps extends WorkspaceProps, EvidenceNavigation {
  source: TrendSearch['source']
  setSource(source: TrendSearch['source']): void
}

/** Request one paid page only on form submission and keep the two sources separate. */
export function Trends({ project, data, busy, save, navigate, source, setSource }: TrendProps): ReactNode {
  const brief = project.brief!
  const previous = data.trends.map(row => row.search)
  const byTopic = previous.find(search => search.source === 'topic')
  const byFeed = previous.find(search => search.source === 'feed')
  const [topic, setTopic] = useState(byTopic?.topic ?? (brief.genre || brief.keywords[0] || '').slice(0, 180))
  const [days, setDays] = useState<7 | 30>(byTopic?.days ?? 7)
  const [region, setRegion] = useState(byFeed?.region ?? brief.targetCountries[0] ?? '')
  const row = data.trends.find(trend => trend.search.source === source)
  const feed = source === 'feed'
  const ready = feed ? /^[A-Z]{2}$/.test(region) : !!topic.trim()

  return <>
    <Section title="TikTok trends">
      <div className="cr-run">
        <Button aria-pressed={!feed} variant={!feed ? 'primary' : 'ghost'} disabled={!!busy}
          onClick={() => setSource('topic')}>By topic</Button>
        <Button aria-pressed={feed} variant={feed ? 'primary' : 'ghost'} disabled={!!busy}
          onClick={() => setSource('feed')}>Trending feed</Button>
      </div>
      <p className="cr-small">{feed
        ? 'See the feed available in a country. Posts can come from anywhere.'
        : 'Find popular posts for a keyword or hashtag.'}</p>
      <form className="mk-trends" onSubmit={event => {
        event.preventDefault()
        if (ready && !busy) void save({ action: 'trends', search: feed
          ? { source: 'feed', region } : { source: 'topic', topic: topic.trim(), days } })
      }}>
        {feed ? <Field label="View feed from">
          <input required value={region} list="mk-markets" placeholder="GB" pattern="[A-Z]{2}" maxLength={2}
            onChange={event => setRegion(event.target.value.toUpperCase())} disabled={!!busy} />
        </Field> : <>
          <Field label="Topic"><input required value={topic} list="mk-topics" maxLength={180} placeholder="e.g. house dance"
            onChange={event => setTopic(event.target.value)} disabled={!!busy} /></Field>
          <Field label="Posted within"><select value={days} disabled={!!busy} onChange={event => setDays(event.target.value === '7' ? 7 : 30)}>
            <option value="7">7 days</option><option value="30">30 days</option>
          </select></Field>
        </>}
        <Button type="submit" variant="primary" icon={feed ? <TrendingUp size={15} /> : <Search size={15} />}
          disabled={!!busy || !ready} busy={busy === 'trends' && 'Loading posts…'}>{feed ? 'Load feed' : 'Find trends'}</Button>
      </form>
      <datalist id="mk-markets">{brief.targetCountries.map(code => <option key={code} value={code} />)}</datalist>
      <datalist id="mk-topics">{[...new Set([brief.genre, ...brief.keywords])].map(term => <option key={term} value={term} />)}</datalist>
      <p className="cr-small">Up to {COST.trends} credit per search · Cached results are free.</p>
    </Section>
    {row ? <Results key={row.id} row={row} navigate={navigate} />
      : <div className="cr-run"><span className="cr-small">Other ways to collect examples</span><ResearchLinks navigate={navigate} /></div>}
  </>
}
