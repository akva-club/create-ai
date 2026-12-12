import assert from 'node:assert/strict'
import type { DailyResult, MarketingStrategy, Opportunity, Project } from '../src/api/types'
import { channelsFor, pitchFor, queryFor, sampleFor, shiftDay, summarize } from '../src/marketing/insights.ts'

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
