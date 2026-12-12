// Самоперевірка parseBrief: `npm run check:brief` (Node ≥ 24 сам знімає типи).
import assert from 'node:assert/strict'
import { BRIEF_QUESTIONS, EMPTY_BRIEF, hundredths, mockBriefTurn, parseBrief } from '../src/lib/brief.ts'

assert.equal(hundredths('1500'), 150000)
assert.equal(hundredths('1 500,5'), 150050)
assert.equal(hundredths('0.07'), 7)
assert.equal(hundredths('19.999'), null)
assert.equal(hundredths('-1'), null)
assert.equal(hundredths('1e3'), null)

const ok = { ...EMPTY_BRIEF, freeText: ' summer ', genre: 'Indie pop', keywords: '#summer, roadtrip, summer', languages: 'uk, en', countries: 'ua, pl', budget: '1000000', reserve: '12.5', startDate: '2027-02-28' }
const r = parseBrief(ok)
assert.deepEqual(r.errors, {})
assert.deepEqual(r.input, { freeText: 'summer', genre: 'Indie pop', keywords: ['summer', 'roadtrip'], languages: ['uk', 'en'], targetCountries: ['UA', 'PL'], targetRegion: '', budgetMinor: 100_000_000, reserveBps: 1250, startDate: '2027-02-28' })

const bad = parseBrief({ ...ok, genre: ' ', keywords: Array.from({ length: 21 }, (_, i) => `k${i}`).join(','), languages: '', countries: 'UA, XX, ZZ', budget: '1000000.01', reserve: '100.01', startDate: '2027-02-30' })
assert.equal(bad.input, null)
assert.deepEqual(Object.keys(bad.errors).sort(), ['budget', 'countries', 'genre', 'keywords', 'languages', 'reserve', 'startDate'])
assert.equal(bad.errors.countries, 'Unknown code: XX, ZZ.')
assert.deepEqual(Object.keys(parseBrief(EMPTY_BRIEF).errors).sort(), ['budget', 'countries', 'genre', 'keywords', 'languages', 'reserve', 'startDate'])
console.log('brief: ok')

// Мок-інтерв'ю: невалідна відповідь лишає крок, «skip» для регіону дає порожній рядок, кінець — повний BriefInput.
let s = { form: EMPTY_BRIEF, step: 0, reply: '' }
for (const a of ['Night drive single', 'drill', 'night, drive', 'uk', 'UA, XX']) s = mockBriefTurn(s.form, s.step, a)
assert.equal(s.step, 4)
assert.match(s.reply, /^Unknown code: XX\./)
for (const a of ['ua', 'skip', '2500,50', '10', '2027-03-01']) s = mockBriefTurn(s.form, s.step, a)
assert.equal(s.step, BRIEF_QUESTIONS.length)
assert.deepEqual(parseBrief(s.form).input, { freeText: 'Night drive single', genre: 'drill', keywords: ['night', 'drive'], languages: ['uk'], targetCountries: ['UA'], targetRegion: '', budgetMinor: 250050, reserveBps: 1000, startDate: '2027-03-01' })
console.log('brief chat: ok')
