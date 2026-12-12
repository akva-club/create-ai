import assert from 'node:assert/strict'
import { intakeWindow, isIntakeResponse, parseIntakeResponse } from '../src/intake/intake.ts'

const answer = { task: 'release_planning', reply: 'What is your release goal?', model: 'fixture-model', source: null }
assert.deepEqual(parseIntakeResponse(answer), answer)
for (const value of [null, [], {}, { ...answer, reply: null }, { ...answer, model: '' }, { ...answer, task: 'execute' }, { ...answer, task: ['release_planning'] }, { ...answer, source: {} }]) assert.equal(isIntakeResponse(value), false)
const source = { kind: 'track', provider: 'Spotify', url: 'https://open.spotify.com/track/abc123', retrievedAt: '2026-12-12T12:00:00+00:00', title: 'Release', artist: null, coverUrl: null, album: null, genre: null, durationMs: null, releaseDate: null, handle: null, providerId: null, bio: null, followerCount: null, missingFields: ['artist'] }
assert.equal(isIntakeResponse({ ...answer, source }), true)
for (const change of [{ kind: ['track'] }, { url: 'javascript:alert(1)' }, { coverUrl: 'data:image/svg+xml,script' }, { retrievedAt: 'invalid' }, { durationMs: -1 }, { missingFields: 'artist' }]) assert.equal(isIntakeResponse({ ...answer, source: { ...source, ...change } }), false)
console.log('intake contract: ok')

const turn = (i: number, content = `m${i}`) => ({ role: i % 2 ? 'assistant' as const : 'user' as const, content })
const long = Array.from({ length: 21 }, (_, i) => turn(i))
assert.deepEqual(intakeWindow(long).map((m) => m.content), long.slice(6).map((m) => m.content))
assert.deepEqual(intakeWindow([turn(1), turn(2)]).map((m) => m.content), ['m2'])
const big = [turn(0, 'a'.repeat(2000)), turn(1, 'b'.repeat(1800)), turn(2, 'c'.repeat(2000)), turn(3, 'd'.repeat(1800)), turn(4, 'e'.repeat(2000))]
assert.deepEqual(intakeWindow(big).map((m) => m.content[0]), ['c', 'd', 'e'])
console.log('intake window: ok')
