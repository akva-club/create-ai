
import assert from 'node:assert/strict'
import { BRIEF_QUESTIONS, EMPTY_BRIEF } from '../src/briefs/briefForm.ts'
import { EMPTY, briefDone, parse, parseStore, load, save, scopeToUser } from '../src/sessions/persist.ts'

const release = { title: 'Night drive', url: 'https://open.spotify.com/track/x', cover: 'https://i.scdn.co/a.jpg', source: 'Spotify', artistHint: null }
const brief = { msgs: [{ from: 'ai', text: 'Q' }, { from: 'me', text: 'A' }], form: { ...EMPTY_BRIEF, freeText: 'A' }, step: 1, text: 'dra' }
const ok = { text: '', release, brief }

assert.deepEqual(parse(JSON.stringify(ok)), ok)
assert.deepEqual(parse(JSON.stringify({ text: 'https://x', release: null, brief: null })), { text: 'https://x', release: null, brief: null })
assert.equal(briefDone(parse(JSON.stringify(ok))), false)
assert.equal(briefDone(parse(JSON.stringify({ ...ok, brief: { ...brief, step: BRIEF_QUESTIONS.length } }))), false)
assert.equal(briefDone(parse(JSON.stringify({ ...ok, brief: { ...brief, step: BRIEF_QUESTIONS.length, revisionId: 'saved-revision' } }))), true)


for (const raw of [null, '', '{', '[]', '42', JSON.stringify({ release })]) assert.equal(parse(raw), EMPTY)
const bad = [
  { ...ok, text: 1 },
  { ...ok, release: { ...release, url: 'javascript:alert(1)' } },
  { ...ok, release: { ...release, cover: 'data:image/png;base64,' } },
  { ...ok, release: { ...release, title: null } },
  { ...ok, release: null },
  { ...ok, brief: { ...brief, step: BRIEF_QUESTIONS.length + 1 } },
  { ...ok, brief: { ...brief, step: 1.5 } },
  { ...ok, brief: { ...brief, msgs: [{ from: 'bot', text: 'x' }] } },
  { ...ok, brief: { ...brief, form: { genre: 'pop' } } },
]
for (const d of bad) assert.equal(parse(JSON.stringify(d)), EMPTY, JSON.stringify(d))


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
