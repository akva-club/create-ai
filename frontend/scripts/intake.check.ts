import assert from 'node:assert/strict'
import { conversationResult, isConversation, parseConversationList, chatContext, isIntakeResponse, parseDraftResponse, parseIntakeResponse } from '../src/intake/intake.ts'
import { parse, EMPTY } from '../src/sessions/persist.ts'
import type { IntakeMessage } from '../src/api/types.ts'
import { budget, creators, marketing, plan, video } from '../src/board/summary.ts'

const answer = { task: 'clarification', reply: 'Share a track link.', model: 'fixture-model', source: null,
  sourceToken: null, brief: null, projectId: null, revisionId: null, conversationId: null }
assert.deepEqual(parseIntakeResponse(answer), answer)
const source = { kind: 'track', provider: 'Spotify', url: 'https://open.spotify.com/track/abc123', retrievedAt: '2026-12-12T12:00:00+00:00', title: 'Release', artist: null, coverUrl: null, album: null, genre: null, durationMs: null, releaseDate: null, handle: null, providerId: null, bio: null, followerCount: null, artistRole: 'unknown', description: null, trackId: null, missingFields: ['artist'] }
const brief = { freeText: 'Build a city series.', genre: 'Indie', keywords: ['indie'], languages: ['en'],
  targetCountries: ['GB'], targetRegion: '', budgetMinor: 43000, reserveBps: 1000, startDate: '2027-01-15',
  actions: { creators: 'Hire local city guides.', plan: 'Post the teaser first', video: 'Film at sunset', budget: 'Split costs across two clips', marketing: 'Try local guides' } }
const preview = { ...answer, task: 'release_planning', reply: brief.freeText, source, sourceToken: 'signed', brief }
const owned = { ...preview, sourceToken: null, conversationId: 'c1', projectId: 'owned', revisionId: 'revision' }
assert.equal(isIntakeResponse(preview), true)
assert.equal(isIntakeResponse(owned), true)
for (const [section, summary] of Object.entries({creators, plan, budget, video, marketing})) {
  assert.equal(summary(null, brief).peek[1], brief.actions[section as keyof typeof brief.actions])
}
assert.equal(budget(null, brief).tiles[0][1], '430.00 EUR')
assert.equal(isIntakeResponse({ ...preview, brief: { ...brief, budgetMinor: 0, reserveBps: 0 } }), true)
for (const value of [null, [], {}, { ...answer, reply: null }, { ...answer, model: '' }, { ...answer, task: 'execute' },
  { ...preview, sourceToken: null }, { ...owned, conversationId: null }, { ...owned, sourceToken: 'guest' }, { ...owned, projectId: null }, { ...owned, revisionId: null },
  { ...preview, brief: null }, { ...preview, source: null },
  ...[{ budgetMinor: -1 }, { budgetMinor: null }, { budgetMinor: 1.5 }, { reserveBps: 10001 }, { keywords: [] },
    { languages: [1] }, { actions: {} }, { startDate: '2027-02-30' }].map((change) => ({ ...preview, brief: { ...brief, ...change } })),
]) assert.equal(isIntakeResponse(value), false)
assert.throws(() => parseIntakeResponse({ ...preview, brief: null }), { code: 'INVALID_RESPONSE' })
for (const change of [{ kind: ['track'] }, { url: 'javascript:alert(1)' }, { coverUrl: 'data:image/svg+xml,script' }, { retrievedAt: 'invalid' }, { durationMs: -1 }, { missingFields: 'artist' }, { artistRole: 'guessed' }]) assert.equal(isIntakeResponse({ ...preview, source: { ...source, ...change } }), false)

const draft = { token: 'signed', source, steps: ['market', 'idea', 'launch', 'content'], next: 'idea',
  parts: { market: { genre: 'Indie', keywords: ['indie'], languages: ['English'], targetCountries: ['GB'], targetRegion: '' } } }
assert.deepEqual(parseDraftResponse({ draft }), { draft })
assert.deepEqual(parseDraftResponse({ result: preview }), { result: preview })
for (const value of [{}, { draft, result: preview }, { draft: { ...draft, next: 'market' } }, { draft: { ...draft, next: 'publish' } },
  { draft: { ...draft, steps: ['idea'] } }, { draft: { ...draft, token: '' } }, { draft: { ...draft, parts: { extra: {} } } },
  { draft: { ...draft, parts: { market: { genre: { html: '<b>' } } } } }, { draft: { ...draft, source: { ...source, kind: 'tiktok_profile' } } },
  { result: { ...preview, brief: null } }]) assert.throws(() => parseDraftResponse(value), { code: 'INVALID_RESPONSE' }, JSON.stringify(value))

const messages: IntakeMessage[] = [{ role: 'user', content: 'Explain the budget.' }, { role: 'assistant', content: 'It covers two clips.' }]
const release = { title: source.title, url: source.url, source: source.provider, cover: null, artistHint: null, projectId: owned.projectId }
const history = { text: source.url, release, conversation: { id: 'c1', facts: [] }, intake: { result: owned, messages } }
assert.deepEqual(parse(JSON.stringify(history)), history)
assert.equal(parse(JSON.stringify({ ...history, release: { ...release, projectId: 'another' } })), EMPTY)
const context = chatContext(Array.from({ length: 10 }, () => messages).flat(), 'Focus on video.')
assert.equal(context.length, 15)
assert.equal(context[0].role, 'user')
assert.equal(context.at(-1)?.content, 'Focus on video.')
const large = messages.map((message) => ({ ...message, content: 'x'.repeat(2000) }))
assert.equal(chatContext([...large, ...large], 'Continue.').length, 3)
console.log('release input, budget, identity, persistence and chat: ok')

// Stored conversations: alternating messages, declared fact keys, observed sources; the latest answer becomes the result.
const conversation = {
  id: 'c1', title: 'Plan this track', createdAt: '2026-12-12T12:00:00+00:00', updatedAt: '2026-12-12T12:01:00+00:00', messageCount: 2,
  release: null, task: 'release_planning', askedQuestions: ['What is your budget?'], sources: [source],
  messages: [{ role: 'user', content: 'Plan this track', model: null }, { role: 'assistant', content: 'What is your budget?', model: 'fixture-model' }],
  facts: [{ key: 'goal', value: 'Promote a single', quote: 'Plan this track', edited: false }],
}
assert.equal(isConversation(conversation), true)
const linked = { ...conversation, release: owned }
assert.equal(isConversation(linked), true)
assert.deepEqual(conversationResult(linked as Parameters<typeof conversationResult>[0]), owned)
assert.equal(isConversation({ ...linked, id: 'other' }), false)
assert.equal(isConversation({ ...linked, release: preview }), false)
assert.deepEqual(conversationResult(conversation as Parameters<typeof conversationResult>[0]), { ...answer, task: 'release_planning', reply: 'What is your budget?', source })
assert.equal(conversationResult({ ...conversation, task: null } as Parameters<typeof conversationResult>[0]), null)
for (const change of [
  { messageCount: 3 }, { task: 'execute' }, { sources: [{ ...source, url: 'javascript:alert(1)' }] },
  { facts: [{ key: 'mood', value: 'calm', quote: null, edited: false }] }, { facts: [{ key: 'goal', value: 'x'.repeat(121), quote: null, edited: true }] },
  { messages: [conversation.messages[1], conversation.messages[0]] }, { updatedAt: 'later' },
]) assert.equal(isConversation({ ...conversation, ...change }), false, JSON.stringify(change))
assert.deepEqual(parseConversationList({ conversations: [{ id: 'c1', title: 'Plan', createdAt: conversation.createdAt, updatedAt: conversation.updatedAt, messageCount: 0 }] }).length, 1)
assert.throws(() => parseConversationList({ conversations: [{ id: 'c1' }] }))
console.log('conversation contract: ok')
