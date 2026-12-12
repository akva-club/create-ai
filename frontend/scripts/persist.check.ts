
import assert from 'node:assert/strict'
import { EMPTY_BRIEF } from '../src/briefs/briefForm.ts'
import { EMPTY, accountChats, briefDone, chats, newChat, parse, parseStore, load, save, scopeToUser } from '../src/sessions/persist.ts'
import { syncConversations } from '../src/intake/conversations.ts'

const release = { title: 'Night drive', url: 'https://open.spotify.com/track/x', cover: 'https://i.scdn.co/a.jpg', source: 'Spotify', artistHint: null }
const brief = { msgs: [{ from: 'ai', text: 'Q' }, { from: 'me', text: 'A' }], form: { ...EMPTY_BRIEF, freeText: 'A' }, text: 'dra' }
const ok = { text: '', release, brief }

assert.deepEqual(parse(JSON.stringify(ok)), ok)
assert.deepEqual(parse(JSON.stringify({ text: 'https://x', release: null, brief: null })), { text: 'https://x', release: null, brief: null })
assert.equal(briefDone(parse(JSON.stringify(ok))), false)
assert.equal(briefDone(parse(JSON.stringify({ ...ok, brief: { ...brief, revisionId: 'saved-revision' } }))), true)
assert.equal(briefDone(parse(JSON.stringify({ ...ok, brief: { ...brief, local: true } }))), true)


for (const raw of [null, '', '{', '[]', '42', JSON.stringify({ release })]) assert.equal(parse(raw), EMPTY)
const bad = [
  { ...ok, text: 1 },
  { ...ok, release: { ...release, url: 'javascript:alert(1)' } },
  { ...ok, release: { ...release, cover: 'data:image/png;base64,' } },
  { ...ok, release: { ...release, title: null } },
  { ...ok, release: null },
  { ...ok, brief: { ...brief, local: 'yes' } },
  { ...ok, brief: { ...brief, msgs: [{ from: 'bot', text: 'x' }] } },
  { ...ok, brief: { ...brief, form: { genre: 'pop' } } },
]
for (const d of bad) assert.equal(parse(JSON.stringify(d)), EMPTY, JSON.stringify(d))

const intake = { messages: [{ role: 'user', content: 'Hi' }, { role: 'assistant', content: 'Hello' }], result: { task: 'clarification', reply: 'Hello', model: 'm', source: null } }
assert.deepEqual(parse(JSON.stringify({ ...ok, intake })).intake, intake)
assert.deepEqual(parse(JSON.stringify({ ...ok, intake: { ...intake, times: [1, 2] } })).intake?.times, [1, 2])
for (const times of [[1], [1, 'x'], 'now']) assert.equal(parse(JSON.stringify({ ...ok, intake: { ...intake, times } })), EMPTY, JSON.stringify(times))


const a = { id: 'a', at: 1, session: ok }
assert.deepEqual(parseStore(JSON.stringify({ cur: 'a', chats: [a, { id: 'b', at: 2, session: bad[0] }] }), null), { cur: 'a', chats: [a], sections: [] })

const sec = { id: 's', name: 'EPs' }
const a2 = { ...a, id: 'c', section: 's', archived: true }
assert.deepEqual(parseStore(JSON.stringify({ cur: 'a', chats: [a, a2, { ...a, id: 'd', archived: 'yes' }], sections: [sec, { id: 1 }] }), null), {
  cur: 'a',
  chats: [a, a2],
  sections: [sec],
})
assert.equal(parseStore(JSON.stringify({ cur: 'zz', chats: [a] }), null).cur, 'a')
const m = parseStore('{', JSON.stringify(ok))
assert.equal(m.chats.length, 1)
assert.deepEqual(m.chats[0].session, ok)
assert.equal(m.cur, m.chats[0].id)
assert.deepEqual(parseStore(null, null).chats[0].session, EMPTY)
console.log('persist: ok')

// Regression fixtures verify isolation; they do not represent server authentication.
const storage = new Map<string, string>()
Object.defineProperty(globalThis, 'localStorage', { value: {
  getItem(key: string): string | null { return storage.get(key) ?? null },
  setItem(key: string, value: string): void { storage.set(key, value) },
} })
save({ text: 'Guest draft' })
assert.equal(scopeToUser('account-a'), true)
assert.equal(load().text, '')
save({ text: 'Private draft A' })
assert.equal(scopeToUser('account-a'), false)
assert.equal(load().text, 'Private draft A')
scopeToUser('account-b')
assert.equal(load().text, '')
save({ text: 'Private draft B' })
scopeToUser(null)
assert.equal(load().text, 'Guest draft')
scopeToUser('account-a')
assert.equal(load().text, 'Private draft A')
scopeToUser('account-b')
assert.equal(load().text, 'Private draft B')
console.log('guest/account draft isolation: ok')

// A chat with only a conversation is kept and listed; its account link and facts round-trip.
const turns = [{ role: 'user', content: 'Plan my single.' }, { role: 'assistant', content: 'What is your budget?' }]
const talk = { text: '', release: null, brief: null, intake: { messages: turns, result: null }, conversation: { id: 'c1', facts: [{ key: 'budget', value: '500 EUR', quote: '500 evrur', edited: false }] } }
assert.deepEqual(parse(JSON.stringify(talk)), talk)
for (const change of [
  { conversation: { id: 'c1', facts: [{ key: 'mood', value: 'calm', quote: null, edited: false }] } },
  { conversation: { facts: [] } },
  { intake: { messages: turns.slice(0, 1), result: null } },
]) assert.equal(parse(JSON.stringify({ ...talk, ...change })), EMPTY, JSON.stringify(change))
console.log('conversation drafts: ok')

// After sign-in, guest conversations move into the account and the account's other conversations appear.
scopeToUser(null)
newChat()
save({ intake: { messages: turns, result: null } })
const stored = (id: string, messages: typeof turns) => ({
  id, title: messages[0]?.content ?? '', createdAt: '2026-12-12T12:00:00+00:00', updatedAt: '2026-12-12T12:00:00+00:00',
  messageCount: messages.length, task: messages.length ? 'clarification' : null,
  messages: messages.map((message, index) => ({ ...message, model: index % 2 ? 'fixture-model' : null })),
  facts: [], sources: [], askedQuestions: [],
})
const imported: unknown[] = []
const api = {
  async conversations() { return [stored('imported-1', turns), stored('remote', turns), stored('empty', [])] },
  async conversation(id: string) { return stored(id, turns) },
  async startConversation(messages: typeof turns) { imported.push(messages); return stored(`imported-${imported.length}`, messages) },
}
scopeToUser('account-c')
await syncConversations(api)
assert.deepEqual(imported, [turns])
assert.deepEqual(chats().map((chat) => [chat.title, chat.conversationId]).sort(), [['Plan my single.', 'imported-1'], ['Plan my single.', 'remote']])
const remote = accountChats().find((chat) => chat.session.conversation?.id === 'remote')!
assert.equal(remote.session.intake?.result?.model, 'fixture-model')
scopeToUser(null)
assert.equal(chats().length, 0)
scopeToUser('account-c')
await syncConversations(api)
assert.equal(imported.length, 1)
assert.equal(accountChats().length, 3)
console.log('conversation sync: ok')
