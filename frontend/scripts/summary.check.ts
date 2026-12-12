// Regression check of the board card figures on projects built by the mock ProjectApi: `npm run check:summary` (Node 24+ strips the types).
import assert from 'node:assert/strict'

const mem = new Map<string, string>()
Object.assign(globalThis, {
  localStorage: { getItem: (k: string) => mem.get(k) ?? null, setItem: (k: string, v: string) => void mem.set(k, v) },
})
const { mockApi: api } = await import('../src/api/mock.ts')
const { budget, creators, marketing, plan, video } = await import('../src/board/summary.ts')

const value = (tiles: [string, string][], key: string) => tiles.find(([k]) => k === key)?.[1]

// Not loaded yet: every card shows its empty state.
assert.deepEqual(creators(null), { tiles: [['Searches', '0'], ['Latest', '—'], ['Shortlist', '0/3']], peek: ['No searches yet', 'a brief comes first'] })
assert.deepEqual(plan(null).peek, ['No content plan yet', 'missing: brief'])
assert.deepEqual(budget(null).tiles, [['Budget', '—'], ['Remaining', '—'], ['Unknown rates', '0']])
assert.deepEqual(video(null).peek, ['No template yet', 'start with idea research'])
assert.deepEqual(marketing(), { tiles: [['Channels', '0'], ['Scheduled', '0'], ['Results', '—']], peek: ['Nothing planned yet', 'it starts from the brief'] })

// A project without a brief still asks for the brief first.
const p = await api.createProject({ title: 'Song', artist: 'Artist', tags: [], sourceUrl: 'https://example.com/t', uploadId: null })
let proj = await api.project(p.id)
assert.deepEqual(creators(proj).peek, ['No searches yet', 'a brief comes first'])
assert.deepEqual(plan(proj).peek, ['No content plan yet', 'missing: brief'])

await api.saveBrief(p.id, {
  freeText: '', genre: 'Indie', keywords: ['indie', 'kyiv'], languages: ['uk'], targetCountries: ['UA'], targetRegion: '', budgetMinor: 100_000, reserveBps: 1_000, startDate: '2027-01-10',
})
proj = await api.project(p.id)
assert.deepEqual(creators(proj).peek, ['No searches yet', 'run the first search'])
assert.deepEqual(plan(proj).peek, ['No content plan yet', 'missing: creator search'])
assert.deepEqual(budget(proj).tiles, [['Budget', '1,000.00 EUR'], ['Remaining', '900.00 EUR'], ['Unknown rates', '0']])
assert.deepEqual(budget(proj).peek, ['Within budget', 'reserve 100.00 EUR'])

// Search and shortlist: the latest run and the shortlist fill.
const run = await api.searchCreators(p.id, 'indie')
const ids = run.matches.map((m) => m.creatorId)
await api.setShortlist(p.id, ids.slice(0, 2))
proj = await api.setCreatorRate(p.id, ids[0], 30_000)
const c = creators(proj)
assert.equal(value(c.tiles, 'Searches'), '1')
assert.equal(value(c.tiles, 'Latest'), `${run.matches.length} found`)
assert.equal(value(c.tiles, 'Shortlist'), '2/3')
assert.equal(c.peek[0], '“indie”')
assert.equal(value(budget(proj).tiles, 'Remaining'), '600.00 EUR')
assert.equal(value(budget(proj).tiles, 'Unknown rates'), '1')
assert.deepEqual(plan(proj).peek, ['No content plan yet', 'ready to generate'])

// The plan card counts distinct days, posts and scripts of the newest campaign.
await api.generateCampaign(p.id, run.id)
proj = await api.project(p.id)
assert.deepEqual(plan(proj).tiles, [['Days', '7/7'], ['Posts', '7'], ['Scripts', '2/2']])
assert.equal(plan(proj).peek[0], 'Plan generated')
const doubled = { ...proj.campaigns[0], result: { ...proj.campaigns[0].result!, planItems: proj.campaigns[0].result!.planItems.flatMap((i) => [i, i]) } }
assert.deepEqual(plan({ ...proj, campaigns: [doubled] }).tiles.slice(0, 2), [['Days', '7/7'], ['Posts', '14']], 'two posts on one day count as one day')
const failed = { ...proj.campaigns[0], status: 'FAILED', result: null }
assert.deepEqual(plan({ ...proj, campaigns: [failed] }).tiles, [['Days', '0/7'], ['Posts', '0'], ['Scripts', '0/2']])
assert.equal(plan({ ...proj, campaigns: [failed] }).peek[0], 'Failed')

// Over budget is reported with the known costs.
const over = { ...proj.budget!, knownCostsMinor: 120_000, remainingMinor: -30_000, withinKnownBudget: false }
assert.deepEqual(budget({ ...proj, budget: over }).peek, ['Over budget', 'known costs 1,200.00 EUR'])

// Video: research first, then templates, then the newest render.
const research = await api.runIdeaResearch(p.id, (await api.ideaResearchPlan(p.id, [], 7)).queries, 7)
proj = await api.project(p.id)
assert.deepEqual(video(proj).peek, ['No template yet', 'pick an idea'])
await api.video!.createVideoTemplate(p.id, { language: 'en', searchRunId: null, referenceVideoId: null, researchRunId: research.id, ideaId: research.data.ideas[0].id })
proj = await api.project(p.id)
assert.deepEqual(video(proj).tiles, [['Research', '1'], ['Templates', '1'], ['Renders', '0']])
assert.deepEqual(video(proj).peek, ['1 template', 'no render yet'])
const render = { id: 'r1', templateId: proj.videoTemplates[0].id, createdAt: '2027-01-12T10:00:00Z', status: 'READY', config: null, error: '', filename: 'a.mp3', uploadId: 'u1', audioDuration: 30 }
assert.deepEqual(video({ ...proj, videoRenders: [render] }).peek, ['Render Ready', '12/01/2027'])

console.log('summary: ok')
