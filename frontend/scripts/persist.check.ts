import assert from 'node:assert/strict'
import { syncConversations } from '../src/intake/conversations.ts'
import {
  accountChats, addSection, chats, deleteSection, getVersion, load, moveToSection, newChat,
  moveGuestHistory, parseStore, save, scopeToUser, sections, storedSession, subscribe,
} from '../src/sessions/persist.ts'

const release = { title: 'Night drive', url: 'https://open.spotify.com/track/x', cover: 'https://i.scdn.co/a.jpg', source: 'Spotify', artistHint: null }
const ok = { text: '', release }

assert.deepEqual(storedSession(ok), ok)
assert.deepEqual(storedSession({ text: 'https://x', release: null }), { text: 'https://x', release: null })
const persisted = { ...ok, release: { ...release, projectId: 'owned-project', artist: 'Artist', uploadId: null } }
assert.deepEqual(storedSession({ ...persisted, brief: { msgs: [{ from: 'ai', text: 'Scripted question' }], step: 9, revisionId: 'local-revision' } }), persisted,
  'Source history survives while local interview data is removed.')

for (const raw of [null, '', '{', '[]', '42', JSON.stringify(ok), JSON.stringify({ cur: 'a', chats: [] })]) {
  const store = parseStore(raw)
  assert.equal(store.chats.length, 1)
  assert.deepEqual(store.chats[0].session, { text: '', release: null })
  assert.equal(store.cur, store.chats[0].id)
}
assert.equal(storedSession({ release }), null)
const bad = [
  { ...ok, text: 1 },
  { ...ok, release: { ...release, url: 'javascript:alert(1)' } },
  { ...ok, release: { ...release, cover: 'data:image/png;base64,' } },
  { ...ok, release: { ...release, title: null } },
  { ...ok, release: { ...release, projectId: {} } },
  { ...ok, release: { ...release, artist: null } },
  { ...ok, intake: { result: {} } },
]
for (const d of bad) assert.equal(storedSession(d), null, JSON.stringify(d))

const intake = { messages: [{ role: 'user', content: 'Hi' }, { role: 'assistant', content: 'Hello' }], result: { task: 'clarification', reply: 'Hello', model: 'm', source: null, brief: null, projectId: null, revisionId: null, conversationId: null, sourceToken: null } }
assert.deepEqual(storedSession({ ...ok, intake })?.intake, intake)
assert.deepEqual(storedSession({ ...ok, intake: { ...intake, times: [1, 2] } })?.intake?.times, [1, 2])
for (const times of [[1], [1, 'x'], 'now']) assert.equal(storedSession({ ...ok, intake: { ...intake, times } }), null, JSON.stringify(times))

const a = { id: 'a', at: 1, session: ok }
assert.deepEqual(parseStore(JSON.stringify({ cur: 'a', chats: [a, { id: 'b', at: 2, session: bad[0] }] })), { cur: 'a', chats: [a], sections: [] })

const sec = { id: 's', name: 'EPs' }
const a2 = { ...a, id: 'c', section: 's', archived: true }
assert.deepEqual(parseStore(JSON.stringify({ cur: 'a', chats: [a, a2, { ...a, id: 'd', archived: 'yes' }], sections: [sec, { id: 1 }] })), {
  cur: 'a',
  chats: [a, a2],
  sections: [sec],
})
assert.equal(parseStore(JSON.stringify({ cur: 'zz', chats: [a] })).cur, 'a')
console.log('persist: ok')

// Regression fixtures verify isolation; they do not represent server authentication.
const storage = new Map<string, string>()
Object.defineProperty(globalThis, 'localStorage', { value: {
  getItem(key: string): string | null { return storage.get(key) ?? null },
  setItem(key: string, value: string): void { storage.set(key, value) },
  removeItem(key: string): void { storage.delete(key) },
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
const talk = { text: '', release: null, intake: { messages: turns, result: null }, conversation: { id: 'c1', facts: [{ key: 'budget', value: '500 EUR', quote: '500 evrur', edited: false }] } }
assert.deepEqual(storedSession(talk), talk)
for (const change of [
  { conversation: { id: 'c1', facts: [{ key: 'mood', value: 'calm', quote: null, edited: false }] } },
  { conversation: { facts: [] } },
  { intake: { messages: turns.slice(0, 1), result: null } },
]) assert.equal(storedSession({ ...talk, ...change }), null, JSON.stringify(change))
console.log('conversation drafts: ok')

// After sign-in, guest conversations move into the account and the account's other conversations appear.
scopeToUser(null)
newChat()
save({ intake: { messages: turns, result: null } })
const stored = (id: string, messages: typeof turns) => ({
  id, title: messages[0]?.content ?? '', createdAt: '2026-12-12T12:00:00+00:00', updatedAt: '2026-12-12T12:00:00+00:00',
  messageCount: messages.length, task: messages.length ? 'clarification' : null,
  messages: messages.map((message, index) => ({ ...message, model: index % 2 ? 'fixture-model' : null })),
  facts: [], sources: [], askedQuestions: [], release: null,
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

const changes: number[] = []
const unsubscribe = subscribe((): void => { changes.push(getVersion()) })
const sectionId = addSection('Singles')
moveToSection(remote.id, sectionId)
assert.equal(chats().find(chat => chat.id === remote.id)?.section, sectionId)
assert.equal(changes.length, 2)
assert.equal(changes[1], changes[0] + 1)
unsubscribe()
deleteSection(sectionId)
assert.equal(chats().find(chat => chat.id === remote.id)?.section, null)
assert.equal(changes.length, 2)
console.log('sidebar sections and subscriptions: ok')

scopeToUser('guest-workspace')
save(talk)
const folder = addSection('New music')
moveToSection(chats()[0].id, folder)
scopeToUser('account-c')
moveGuestHistory('guest-workspace')
moveGuestHistory('guest-workspace')
assert.equal(load().conversation?.id, 'c1')
assert.equal(chats().length, 3)
assert.equal(chats().find(chat => chat.active)?.section, folder)
assert.deepEqual(sections(), [{ id: folder, name: 'New music' }])
scopeToUser('guest-workspace')
assert.equal(chats().length, 0)
console.log('guest transfer: ok')
