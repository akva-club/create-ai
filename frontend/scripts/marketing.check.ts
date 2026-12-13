import assert from 'node:assert/strict'
import type { MarketingSearch, MarketingStrategy, Opportunity, Project, TrendVideo } from '../src/api/types'
import { tikTokAuthor, tikTokPlaylist } from '../src/common/tiktok.ts'
import { audienceSamples, captionTags, channelsFor, pitchFor, queryFor, repeatedTags, searchStatus, trendLabel, trendSample } from '../src/marketing/insights.ts'

const posts: TrendVideo[] = ['0', '9007199254740992', '9007199254740993', null].map((likes, index) => ({
  providerVideoId: String(index + 1), url: 'https://www.tiktok.com/@artist/video/' + (index + 1),
  likes, coverUrl: null, views: null, publishedAt: null, caption: ['#House #HOUSE', 'Night #house', 'Night #dance', '#dance'][index],
}))
const saved = { ...posts[1], views: '9007199254740993', coverUrl: 'https://example.org/cover.jpg' }

// A matching post can be in the recent row, beyond that row or absent from the sample.
assert.deepEqual(tikTokPlaylist([...posts, posts[1]]), posts)
assert.deepEqual(tikTokPlaylist([...posts, posts[3]]), posts)
assert.deepEqual(tikTokPlaylist([posts[0], saved]), [posts[0], saved])
assert.deepEqual(tikTokPlaylist([{ ...saved, url: 'https://example.org/video/2' }, { ...saved, providerVideoId: '5' }]), [])
assert.equal(tikTokAuthor(saved), '@artist')
assert.equal(tikTokAuthor({ ...saved, url: 'https://www.tiktok.com/@/video/2' }), 'TikTok')

const project = {
  title: 'Night Light', artist: 'North', sourceUrl: 'https://open.spotify.com/track/abc',
  brief: { id: 'current', genre: 'House', targetCountries: ['GB', 'NL'], keywords: ['dance'], freeText: 'Private draft' },
  ideaResearchRuns: [
    { briefRevisionId: 'old', data: { videos: [posts[0]] } },
    { briefRevisionId: 'current', data: null },
    { briefRevisionId: 'current', createdAt: '2026-03-01T12:00:00Z', data: { videos: [
      { ...posts[0], views: '9007199254740992' }, saved, saved, posts[2], { ...posts[3], views: '0' },
      { ...saved, providerVideoId: '5' }, { ...posts[0], url: 'https://example.org/video/1' },
    ] } },
  ],
  searches: [
    { briefRevisionId: 'old', references: posts },
    { briefRevisionId: 'current', createdAt: '2026-03-02T12:00:00Z', references: [posts[3]] },
  ],
} as unknown as Project
assert.equal(queryFor(project, 'Playlist'), 'House dance playlist submissions United Kingdom')
assert.match(queryFor(project, 'Radio', 'NL'), /Netherlands$/)
assert.equal(queryFor(project, 'Playlist', ''), 'House dance playlist submissions')
const metal = { ...project, brief: { ...project.brief!, genre: 'Nu metal and alternative metal', keywords: ['nu metal', 'alternative metal'] } }
assert.equal(queryFor(metal, 'Playlist', 'US'), 'Nu metal and alternative metal playlist submissions United States')
const search: MarketingSearch = { jobId: 'job', url: 'https://www.bing.com/search?q=music', code: '', requestKey: 'key', captureIds: [], channel: 'Press', query: 'music',
  status: 'QUEUED', automatic: true, message: '', createdAt: '2026-03-01T12:00:00Z', skipped: 0 }
assert.equal(searchStatus(search).tone, 'info')
assert.equal(searchStatus({ ...search, status: 'FAILED', code: 'SEARCH_BLOCKED' }).text, 'Search blocked')
assert.equal(searchStatus({ ...search, status: 'FAILED', code: 'SEARCH_NO_RESULTS' }).text, 'No matches')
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
const trend = { videos: posts, retrievedAt: '2026-03-03T12:00:00Z', cached: true, creditsCharged: 0 }
const [topic, feed, video, creators] = audienceSamples(project, [
  { ...trend, id: 'a', search: { source: 'topic', topic: 'House', days: 7 } },
  { ...trend, id: 'b', search: { source: 'feed', region: 'GB' } },
])
assert.deepEqual(topic.videos.map(post => post.providerVideoId), ['3', '2', '1', '4'])
assert.deepEqual(feed.videos, posts)
assert.equal(video.source, 'video')
assert.deepEqual(video.videos.map(post => post.providerVideoId), ['2', '1', '4', '3'])
assert.deepEqual(video.videos[0], saved)
assert.equal(video.videos[1].url, posts[0].url)
assert.deepEqual(video.tags, [['#house', 2], ['#dance', 2]])
assert.equal(creators.source, 'creators')
assert.deepEqual(creators.videos, [posts[3]])
assert.deepEqual(creators.tags, [])
assert.deepEqual(audienceSamples({ ...project, brief: { ...project.brief!, id: 'new' } }, []), [])
assert.deepEqual([...captionTags('#Guitar #guitar #guitartabs')], ['#guitar', '#guitartabs'])
assert.equal(captionTags('#guitartabs').has('#guitar'), false)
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
console.log('Marketing checks passed.')
