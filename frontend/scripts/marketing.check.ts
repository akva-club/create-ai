import assert from 'node:assert/strict'
import type { DailyResult, MarketingSearch, MarketingStrategy, Opportunity, Project, TrendVideo } from '../src/api/types'
import { channelsFor, pitchFor, queryFor, repeatedTags, sampleFor, searchStatus, shiftDay, summarize, trendLabel, trendSample } from '../src/marketing/insights.ts'

const project = {
  title: 'Night Light', artist: 'North', sourceUrl: 'https://open.spotify.com/track/abc',
  brief: { id: 'current', genre: 'House', targetCountries: ['GB', 'NL'], keywords: ['dance'], freeText: 'Private draft' },
  ideaResearchRuns: [
    { briefRevisionId: 'old', data: { videos: [{ caption: 'old' }] } },
    { briefRevisionId: 'current', data: { videos: [
      { providerVideoId: 'a', caption: '#House #HOUSE tonight', views: '9007199254740993', url: 'https://example.org/a' },
      { providerVideoId: 'a', caption: '#House #HOUSE tonight', views: '9007199254740993', url: 'https://example.org/a' },
      { providerVideoId: 'b', caption: '#house new beat', views: null, url: 'https://example.org/b' },
    ] } },
  ],
  searches: [],
} as unknown as Project
assert.equal(queryFor(project, 'Playlist'), 'House dance playlist curator submit music United Kingdom')
assert.match(queryFor(project, 'Radio', 'NL'), /Netherlands$/)
assert.equal(queryFor(project, 'Playlist', ''), 'House dance playlist curator submit music')
const search: MarketingSearch = { jobId: 'job', requestKey: 'key', captureIds: [], channel: 'Press', query: 'music',
  status: 'QUEUED', automatic: true, message: '', createdAt: '2026-03-01T12:00:00Z', skipped: 0 }
assert.equal(searchStatus(search).tone, 'info')
assert.equal(searchStatus({ ...search, status: 'WAITING_FOR_USER' }).text, 'Waiting for your input')
assert.equal(searchStatus({ ...search, status: 'FAILED', captureIds: ['a'] }).tone, 'err')
const finished = { ...search, status: 'SUCCEEDED' }
assert.equal(searchStatus(finished).text, 'No readable pages found')
assert.equal(searchStatus({ ...finished, captureIds: ['a'] }).text, '1 page found')
assert.equal(searchStatus({ ...finished, captureIds: ['a', 'b'] }).text, '2 pages found')
assert.match(queryFor(project, 'Mentions', ''), /^"North" "Night Light"/)
assert.doesNotMatch(queryFor(project, 'Trends'), /Private/)
const news: Project = { ...project, artist: '', title: 'Town hall', sourceUrl: null,
  brief: { ...project.brief!, promotion: 'news', genre: 'Local news', keywords: ['Town hall'] } }
assert.equal(channelsFor(news).Playlist, undefined)
assert.doesNotMatch(queryFor(news, 'Social'), /music|playlist/i)
assert.doesNotMatch(pitchFor(news, { channel: 'Social', url: 'https://example.org/', matches: ['news'] } as Opportunity,
  { participation: 'Please share the update.' } as MarketingStrategy), /music|playlist|release/i)
const sample = sampleFor(project)
assert.equal(sample.size, 2)
assert.deepEqual(sample.tags, [['#house', 2]])
assert.equal(sample.references[0].views, '9007199254740993')
const posts: TrendVideo[] = ['0', '9007199254740992', '9007199254740993', null].map((likes, index) => ({
  providerVideoId: String(index + 1), url: 'https://www.tiktok.com/@artist/video/' + (index + 1),
  likes, views: null, publishedAt: null, caption: ['#House #HOUSE', 'Night #house', 'Night #dance', '#dance'][index],
}))
// Combining marks belong to the tag. Distinct vowel signs must never collapse into a shared stem.
const music = '#\u0928\u0943\u0924\u094D\u092F'
const jobs = '#\u0928\u094C\u0915\u0930\u0940'
assert.deepEqual(repeatedTags([{ caption: music }, { caption: jobs }]), [])
assert.deepEqual(repeatedTags([{ caption: music + ' ' + music }, { caption: music }]), [[music, 2]])
assert.deepEqual(repeatedTags([{ caption: '#CAF\u00c9 #cafe\u0301' }, { caption: '#cafe\u0301' }]), [['#caf\u00e9', 2]])
assert.equal(trendSample([{ ...posts[0], caption: '#cafe\u0301' }], 'feed', 'CAF\u00c9').videos.length, 1)
const ranked = trendSample(posts, 'topic', '')
assert.deepEqual(ranked.videos.map(video => video.providerVideoId), ['3', '2', '1', '4'])
assert.deepEqual(ranked.tags, [['#dance', 2], ['#house', 2]])
assert.deepEqual(trendSample(posts, 'feed', ' HOUSE ').videos, posts.slice(0, 2))
assert.deepEqual(trendSample(posts, 'feed', 'house night'), { videos: [posts[1]], tags: [] })
assert.deepEqual(trendSample(posts, 'feed', 'missing'), { videos: [], tags: [] })
assert.match(trendLabel({ source: 'feed', region: 'GB' }), /GB proxy/)
assert.match(trendLabel({ source: 'topic', topic: 'Night drive', days: 30 }), /Night drive.*30 days/)
const pitch = pitchFor(project, { channel: 'Press', url: 'https://www.editor.example.org/music', matches: ['house'] } as Opportunity, { press: 'A new sound for midnight.' } as MarketingStrategy)
assert.match(pitch, /Hello editor.example.org team/)
assert.match(pitch, /sound for midnight/)
assert.match(pitch, /release roundup/)
const day: DailyResult = { action: 'result', day: '2026-03-01', channel: 'Press', spendMinor: 501,
  impressions: 1200, clicks: 0, listeners: 2, reactions: null, shares: null, mentions: null, soundUses: null, playlistAdds: null }
assert.equal(summarize([day]).cost, 251)
assert.equal(summarize([day, { ...day, listeners: null }]).cost, null)
assert.equal(summarize([{ ...day, listeners: 0 }]).cost, null)
assert.equal(summarize([day]).totals.clicks, 0)
assert.equal(summarize([day]).totals.shares, null)
assert.equal(shiftDay(day.day, -1), '2026-02-28')
assert.equal(shiftDay('2024-03-01', -1), '2024-02-29')
console.log('Marketing checks passed.')
