import assert from 'node:assert/strict'
import { isIntakeResponse, parseIntakeResponse } from '../src/intake/intake.ts'

const answer = { task: 'release_planning', reply: 'What is your release goal?', model: 'fixture-model', source: null }
assert.deepEqual(parseIntakeResponse(answer), answer)
for (const value of [null, [], {}, { ...answer, reply: null }, { ...answer, model: '' }, { ...answer, task: 'execute' }, { ...answer, task: ['release_planning'] }, { ...answer, source: {} }]) assert.equal(isIntakeResponse(value), false)
const source = { kind: 'track', provider: 'Spotify', url: 'https://open.spotify.com/track/abc123', retrievedAt: '2026-12-12T12:00:00+00:00', title: 'Release', artist: null, coverUrl: null, album: null, genre: null, durationMs: null, releaseDate: null, handle: null, providerId: null, bio: null, followerCount: null, missingFields: ['artist'] }
assert.equal(isIntakeResponse({ ...answer, source }), true)
for (const change of [{ kind: ['track'] }, { url: 'javascript:alert(1)' }, { coverUrl: 'data:image/svg+xml,script' }, { retrievedAt: 'invalid' }, { durationMs: -1 }, { missingFields: 'artist' }]) assert.equal(isIntakeResponse({ ...answer, source: { ...source, ...change } }), false)
console.log('intake contract: ok')
