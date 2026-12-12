import assert from 'node:assert/strict'
import { conversationResult, intakeWindow, isConversation, isIntakeResponse, parseConversationList, parseIntakeResponse } from '../src/intake/intake.ts'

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

// Stored conversations: alternating messages, declared fact keys, observed sources; the latest answer becomes the result.
const conversation = {
  id: 'c1', title: 'Plan this track', createdAt: '2026-12-12T12:00:00+00:00', updatedAt: '2026-12-12T12:01:00+00:00', messageCount: 2,
  task: 'release_planning', askedQuestions: ['What is your budget?'], sources: [source],
  messages: [{ role: 'user', content: 'Plan this track', model: null }, { role: 'assistant', content: 'What is your budget?', model: 'fixture-model' }],
  facts: [{ key: 'goal', value: 'Promote a single', quote: 'Plan this track', edited: false }],
}
assert.equal(isConversation(conversation), true)
assert.deepEqual(conversationResult(conversation as Parameters<typeof conversationResult>[0]), { task: 'release_planning', reply: 'What is your budget?', model: 'fixture-model', source })
assert.equal(conversationResult({ ...conversation, task: null } as Parameters<typeof conversationResult>[0]), null)
for (const change of [
  { messageCount: 3 }, { task: 'execute' }, { sources: [{ ...source, url: 'javascript:alert(1)' }] },
  { facts: [{ key: 'mood', value: 'calm', quote: null, edited: false }] }, { facts: [{ key: 'goal', value: 'x'.repeat(121), quote: null, edited: true }] },
  { messages: [conversation.messages[1], conversation.messages[0]] }, { updatedAt: 'later' },
]) assert.equal(isConversation({ ...conversation, ...change }), false, JSON.stringify(change))
assert.deepEqual(parseConversationList({ conversations: [{ id: 'c1', title: 'Plan', createdAt: conversation.createdAt, updatedAt: conversation.updatedAt, messageCount: 0 }] }).length, 1)
assert.throws(() => parseConversationList({ conversations: [{ id: 'c1' }] }))
console.log('conversation contract: ok')
