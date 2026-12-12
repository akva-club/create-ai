import { isMusic } from '../briefs/promotion.ts'
import { countryName } from '../common/format.ts'
import type { DailyResult, MarketingChannel, MarketingSearch, MarketingStrategy, Opportunity, Project, TrendSearch, TrendVideo } from '../api/types'

/** Describe the actual job outcome using only the review cards linked to that search. */
export function searchStatus(row: MarketingSearch): { text: string; tone: 'info' | 'ok' | 'warn' | 'err' } {
  const count = row.captureIds.length
  switch (row.status) {
    case 'SUCCEEDED': return count
      ? { text: count === 1 ? '1 page found' : count + ' pages found', tone: 'ok' }
      : { text: 'No readable pages found', tone: 'warn' }
    case 'FAILED': return { text: 'Search failed', tone: 'err' }
    case 'CANCELLED': return { text: 'Search cancelled', tone: 'warn' }
    case 'EXPIRED': return { text: 'Search timed out', tone: 'warn' }
    case 'PAUSED': return { text: 'Search paused', tone: 'warn' }
    case 'WAITING_FOR_USER': return { text: 'Waiting for your input', tone: 'warn' }
    case 'QUEUED': return { text: 'Search queued', tone: 'info' }
    default: return { text: 'Searching…', tone: 'info' }
  }
}

const searches: Record<MarketingChannel, string> = {
  Playlist: 'playlist curator submit music',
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
  const terms = channel === 'Mentions' ? [project.artist, project.title].filter(Boolean).map(term => `"${term}"`)
    : [b.genre, b.keywords.find(term => !term.toLowerCase().includes(b.genre.toLowerCase()))]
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

/** Rank tags by distinct captions containing them, counting each tag once per video. */
export function repeatedTags(videos: Pick<TrendVideo, 'caption'>[]): [string, number][] {
  const tags = new Map<string, number>()
  for (const video of videos) {
    for (const tag of new Set(normalizedCaption(video.caption).match(/#[\p{L}\p{N}_][\p{L}\p{N}\p{M}_\u200c\u200d]*/gu) ?? [])) tags.set(tag, (tags.get(tag) ?? 0) + 1)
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

/** Compare distinct videos and recurring tags only within the latest saved brief sample. */
export function sampleFor(project: Project): { tags: [string, number][]; size: number; references: { url: string; caption: string; views: string | null }[]; date?: string } {
  const research = project.ideaResearchRuns.find(run => run.briefRevisionId === project.brief?.id && run.data?.videos.length)
  const search = project.searches.find(run => run.briefRevisionId === project.brief?.id && run.references.length)
  const useResearch = research && (!search || research.createdAt >= search.createdAt)
  const videos = useResearch ? research.data!.videos : search?.references ?? []
  const unique = [...new Map(videos.map(video => [video.providerVideoId, video])).values()]
  return {
    tags: repeatedTags(unique),
    size: unique.length, date: useResearch ? research.createdAt : search?.createdAt,
    references: unique.filter(v => v.url.startsWith('https://')).sort((a, b) => byCount(a.views, b.views)).slice(0, 3),
  }
}

export const metrics = {
  impressions: 'Impressions', reactions: 'Reactions', shares: 'Shares', clicks: 'Clicks',
  listeners: 'New listeners', mentions: 'Mentions', soundUses: 'Sound uses', playlistAdds: 'Playlist adds',
}
export type Metric = keyof typeof metrics
export const metricKeys = Object.keys(metrics) as Metric[]

/** Treat blanks as missing and restrict cost calculations to days with measured listeners. */
export function summarize(rows: DailyResult[]): { spend: number; cost: number | null; totals: Record<Metric, number | null> } {
  const totals = {} as Record<Metric, number | null>
  for (const key of metricKeys) {
    const values = rows.flatMap(row => row[key] === null ? [] : [row[key]])
    totals[key] = values.length ? values.reduce((sum, n) => sum + n, 0) : null
  }
  const spend = rows.reduce((sum, row) => sum + row.spendMinor, 0)
  return { spend, totals, cost: totals.listeners && rows.every(row => row.listeners !== null) ? Math.round(spend / totals.listeners) : null }
}

/** Return dates relative to the selected local calendar day without DST shifts. */
export function shiftDay(day: string, delta: number): string {
  const d = new Date(day + 'T00:00:00Z')
  d.setUTCDate(d.getUTCDate() + delta)
  return d.toISOString().slice(0, 10)
}
