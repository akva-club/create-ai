import { isMusic } from '../briefs/promotion.ts'
import { browserFailure } from '../browser/contracts.ts'
import { countryName } from '../common/format.ts'
import { tikTokPlaylist } from '../common/tiktok.ts'
import type { MarketingChannel, MarketingSearch, MarketingStrategy, MarketingTrend, Opportunity, Project, TrendSearch, TrendVideo } from '../api/types'

/** Describe the actual job outcome using only the review cards linked to that search. */
export function searchStatus(row: MarketingSearch): { text: string; tone: 'info' | 'ok' | 'warn' | 'err' } {
  const count = row.captureIds.length
  switch (row.status) {
    case 'SUCCEEDED': return count
      ? { text: count === 1 ? '1 page found' : count + ' pages found', tone: 'ok' }
      : { text: 'No readable pages found', tone: 'warn' }
    case 'FAILED': {
      const reason = browserFailure(row.code)
      return reason ? { text: reason, tone: 'warn' } : { text: 'Search failed', tone: 'err' }
    }
    case 'CANCELLED': return { text: 'Search cancelled', tone: 'warn' }
    case 'EXPIRED': return { text: 'Search timed out', tone: 'warn' }
    case 'PAUSED': return { text: 'Search paused', tone: 'warn' }
    case 'WAITING_FOR_USER': return { text: 'Waiting for your input', tone: 'warn' }
    case 'QUEUED': return { text: 'Search queued', tone: 'info' }
    default: return { text: 'Searching…', tone: 'info' }
  }
}

const searches: Record<MarketingChannel, string> = {
  Playlist: 'playlist submissions',
  Press: 'music blog new release submissions',
  Community: 'music community Discord Reddit Facebook promotion rules',
  Social: 'music discovery pages TikTok Instagram YouTube submissions',
  Radio: 'independent radio DJ podcasts submit music',
  Submissions: 'music submission platforms guidelines fees',
  Brand: 'brand artist partnerships music collaborations',
  Sync: 'music licensing film games submit tracks sync',
  'Similar artists': 'similar artists independent release campaign case study',
  Trends: 'recent music trends short video challenges',
  Mentions: 'music review playlist',
}

const creatorSearches = {
  Community: 'community groups discussion rules',
  Social: 'short video pages features submissions',
  Press: 'blogs newsletters guest contributions',
  Brand: 'creator partnerships collaborations',
  Submissions: 'guest submissions editorial guidelines',
  Trends: 'recent short video formats and trends',
  Mentions: 'posts and coverage',
}

/** Restrict music-specific outlets and vocabulary to recording campaigns. */
export function channelsFor(project: Project): Partial<Record<MarketingChannel, string>> {
  return isMusic(project.brief) ? searches : creatorSearches
}

/** Compose a public query without leaking private instructions, budget, or chat. */
export function queryFor(project: Project, channel: MarketingChannel, market = project.brief?.targetCountries[0] ?? ''): string {
  const b = project.brief
  if (!b) return ''
  const genre = b.genre.trim().toLowerCase()
  const terms = channel === 'Mentions' ? [project.artist, project.title].filter(Boolean).map(term => `"${term}"`)
    : [b.genre, b.keywords.find(term => {
      const keyword = term.trim().toLowerCase()
      return !genre.includes(keyword) && !keyword.includes(genre)
    })]
  return [...terms, channelsFor(project)[channel], market && countryName(market)]
    .filter(Boolean).join(' ').slice(0, 500)
}

const requests: Record<MarketingChannel, string> = {
  Playlist: 'Would you consider it for a playlist update?',
  Press: 'Could this fit an upcoming release roundup?',
  Community: 'Is there a community thread where I could share it for feedback?',
  Social: 'Would you feature a clip on your music page?',
  Radio: 'Would you consider it for your next show?',
  Submissions: 'Could you advise on the submission process?',
  Brand: 'Would you be open to discussing a campaign collaboration?',
  Sync: 'Are you reviewing music for any upcoming briefs?',
  'Similar artists': 'Would you be interested in a joint session?',
  Trends: 'Could we explore a short video together?',
  Mentions: 'Would you like more details about the release?',
}

/** Personalize reusable generated copy without sending captured material to a model. */
export function pitchFor(project: Project, item: Opportunity, plan: MarketingStrategy): string {
  const release = [project.artist, project.title].filter(Boolean).join(' — ')
  const music = isMusic(project.brief)
  const subject = !music ? `Story idea · ${release}` : `${item.channel === 'Press' ? 'Release for review' : 'Music submission'} · ${release}`
  const recipient = new URL(item.url).hostname.replace(/^www\./, '')
  const fit = item.matches.length ? `I found your page while looking for ${item.matches.slice(0, 2).join(' and ')}${music ? ' music' : ''}.` : ''
  const angle = item.channel === 'Press' ? plan.press : ['Social', 'Community', 'Trends'].includes(item.channel) ? plan.participation : plan.pitch
  return [subject, `Hello ${recipient} team,`, [fit, release + '.', angle].filter(Boolean).join(' '),
    music ? requests[item.channel] : 'Would this be useful to your audience?', project.sourceUrl, project.artist].filter(Boolean).join('\n\n')
}

/** Compare canonically equivalent captions and filters in the same Unicode form. */
function normalizedCaption(text: string): string {
  return text.toLowerCase().normalize('NFC')
}

/** Match complete hashtags in both the counts and the gallery filter. */
export function captionTags(caption: string): Set<string> {
  return new Set(normalizedCaption(caption).match(/#[\p{L}\p{N}_][\p{L}\p{N}\p{M}_\u200c\u200d]*/gu) ?? [])
}

/** Rank tags by distinct captions containing them, counting each tag once per video. */
export function repeatedTags(videos: Pick<TrendVideo, 'caption'>[]): [string, number][] {
  const tags = new Map<string, number>()
  for (const video of videos) {
    for (const tag of captionTags(video.caption)) tags.set(tag, (tags.get(tag) ?? 0) + 1)
  }
  return [...tags].filter(([, count]) => count > 1).sort((a, b) => b[1] - a[1]).slice(0, 8)
}

/** Sort exact counts descending, after placing unknown values below measured zeroes. */
function byCount(a: string | null, b: string | null): number {
  const left = BigInt(a ?? '-1'), right = BigInt(b ?? '-1')
  return left === right ? 0 : left > right ? -1 : 1
}

/** Label a collection without treating a lone post as a recurring signal. */
export function postCount(count: number): string {
  return count + (count === 1 ? ' post' : ' posts')
}

/** Describe the saved request independently of any unsubmitted edits. */
export function trendLabel(search: TrendSearch): string {
  return search.source === 'topic' ? '“' + search.topic + '” · ' + search.days + ' days' : 'Trending feed · ' + search.region + ' proxy'
}

/** Keep regional feed order and filter captions locally. Rank topic examples by exact likes. */
export function trendSample(videos: TrendVideo[], source: TrendSearch['source'], filter: string): {
  videos: TrendVideo[]; tags: [string, number][]
} {
  const terms = normalizedCaption(filter.trim()).split(/\s+/).filter(Boolean)
  const matches = videos.filter(video => {
    const caption = normalizedCaption(video.caption)
    return terms.every(term => caption.includes(term))
  })
  if (source === 'topic') matches.sort((a, b) => byCount(a.likes, b.likes) || byCount(a.views, b.views))
  return { videos: matches, tags: repeatedTags(matches) }
}

export interface AudienceSample {
  source: TrendSearch['source'] | 'video' | 'creators'
  title: string
  date: string
  videos: TrendVideo[]
  tags: [string, number][]
}

/** Rank distinct public references by exact views without changing the saved run. */
function referenceSample(source: 'video' | 'creators', date: string, posts: TrendVideo[]): AudienceSample {
  const videos = tikTokPlaylist(posts).sort((a, b) => byCount(a.views, b.views))
  const title = source === 'video' ? 'Video research' : 'Creator search'
  return { source, date, title, videos, tags: repeatedTags(videos) }
}

/** Keep the current brief's trend pages and latest nonempty research runs separate. */
export function audienceSamples(project: Project, trends: MarketingTrend[]): AudienceSample[] {
  const samples: AudienceSample[] = trends.map(row => ({
    source: row.search.source, title: trendLabel(row.search), date: row.retrievedAt,
    ...trendSample(row.videos, row.search.source, ''),
  }))
  const revision = project.brief?.id
  const research = project.ideaResearchRuns.find(run => run.briefRevisionId === revision && run.data?.videos.length)
  const search = project.searches.find(run => run.briefRevisionId === revision && run.references.length)
  if (research?.data) samples.push(referenceSample('video', research.createdAt, research.data.videos))
  if (search) samples.push(referenceSample('creators', search.createdAt, search.references))
  return samples
}
