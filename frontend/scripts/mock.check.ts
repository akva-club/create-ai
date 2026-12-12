// Self-check of the mock ProjectApi against the contract rules: `npm run check:mock` (Node 24+ strips the types).
import assert from 'node:assert/strict'

const mem = new Map<string, string>()
Object.assign(globalThis, {
  localStorage: { getItem: (k: string) => mem.get(k) ?? null, setItem: (k: string, v: string) => void mem.set(k, v) },
})
const { mockApi: api, guestProjects } = await import('../src/api/mock.ts')
const studio = api.video!

const rejects = (p: Promise<unknown>, code: string) => assert.rejects(p, (e: { code?: string }) => e.code === code)

await rejects(api.createProject({ title: 'T', artist: 'A', tags: [], sourceUrl: null, uploadId: null }), 'VALIDATION_ERROR')
const p = await api.createProject({ title: 'Song', artist: 'Artist', tags: [], sourceUrl: 'https://example.com/t', uploadId: null })
assert.equal(p.budget, null)
const brief = await api.saveBrief(p.id, {
  freeText: '', genre: 'Indie', keywords: ['indie', 'kyiv'], languages: ['uk'], targetCountries: ['UA'], targetRegion: '', budgetMinor: 100_000, reserveBps: 1_000, startDate: '2027-01-10',
})
assert.equal(brief.version, 1)

const run = await api.searchCreators(p.id, ' indie ')
assert.equal(run.query, 'indie')
assert.equal(run.matches.length, 5)
assert.ok(run.matches.every((m, i, a) => i === 0 || a[i - 1].contentFitScore >= m.contentFitScore), 'matches score-descending')
assert.ok(run.matches.some((m) => m.sampleSize < 3 && m.warnings.includes('INSUFFICIENT_SAMPLE')))
const cached = await api.searchCreators(p.id, 'indie')
assert.equal(cached.status, 'CACHED')
assert.equal(cached.creditsCharged, 0)
assert.deepEqual(cached.matches.map((m) => m.creatorId), run.matches.map((m) => m.creatorId))

const ids = run.matches.map((m) => m.creatorId)
await rejects(api.setShortlist(p.id, ids.slice(0, 4)), 'VALIDATION_ERROR')
let proj = await api.setShortlist(p.id, ids.slice(0, 2))
assert.deepEqual(proj.budget, { currency: 'EUR', budgetMinor: 100_000, reserveMinor: 10_000, knownCostsMinor: 0, remainingMinor: 90_000, unknownRates: 2, withinKnownBudget: true })
proj = await api.setCreatorRate(p.id, ids[0], 50_000)
await rejects(api.setCreatorRate(p.id, ids[1], 40_001), 'VALIDATION_ERROR')
proj = await api.setShortlist(p.id, [ids[0], ids[2]])
assert.equal(proj.shortlist[0].rateMinor, 50_000, 'kept creator keeps rate')
assert.equal(proj.shortlist[1].rateMinor, null, 'new creator has no rate')

const a1 = await api.verifyAudience(p.id, ids[0], false)
const a2 = await api.verifyAudience(p.id, ids[0], false)
assert.equal(a2.provenance.snapshotId, a1.provenance.snapshotId, 'saved report is not refetched')
assert.ok(a1.countries.reduce((s, c) => s + c.share, 0) <= 1)

const mixed = await api.refreshCreatorMetrics(p.id, run.id, ids[1])
assert.equal(mixed.status, 'MIXED')

const plan = await api.generateCampaign(p.id, mixed.id)
assert.equal(plan.status, 'TEMPLATE_FALLBACK', 'mock never claims a model run')
assert.equal(plan.result!.planItems.length, 7)
assert.deepEqual(plan.result!.planItems.map((x) => x.date), ['2027-01-10', '2027-01-11', '2027-01-12', '2027-01-13', '2027-01-14', '2027-01-15', '2027-01-16'])
assert.equal(plan.result!.videoScripts.length, 2)
await api.setShortlist(p.id, [])
await rejects(api.generateCampaign(p.id, mixed.id), 'INSUFFICIENT_DATA')
await api.setShortlist(p.id, [ids[0], ids[2]])
const brief2 = await api.saveBrief(p.id, { ...brief, budgetMinor: 200_000 })
assert.equal(brief2.version, 2)
await rejects(api.generateCampaign(p.id, mixed.id), 'VALIDATION_ERROR')

await rejects(api.saveOutreachDraft(p.id, ids[0], 'x'.repeat(4001)), 'VALIDATION_ERROR')
await api.saveOutreachDraft(p.id, ids[0], 'Hi!')
proj = await api.project(p.id)
assert.equal(proj.searches.length, 3)
assert.equal(proj.drafts[0].body, 'Hi!')
// Video: free query plan, research and regroup, template bases, render.
const plan2 = await api.ideaResearchPlan(p.id, [], 7)
assert.ok(plan2.queries.length >= 1 && plan2.queries.length <= 3)
await rejects(api.runIdeaResearch(p.id, ['a', 'a'], 7), 'VALIDATION_ERROR')
await rejects(api.runIdeaResearch(p.id, ['a'], 14), 'VALIDATION_ERROR')
const res = await api.runIdeaResearch(p.id, plan2.queries, 7)
assert.ok(res.data.videos.length <= 30)
assert.ok(res.data.videos.every((v) => v.ageDays <= 7), 'only videos inside the window')
assert.ok(res.data.ideas.length <= 3 && res.data.ideas.every((i) => i.referenceVideos.length >= 1 && i.referenceVideos.length <= 5))
assert.notEqual(res.generationMode, 'OLLAMA', 'mock never claims a model run')
const regroup = await api.regroupIdeaResearch(p.id, res.id)
assert.equal(regroup.status, 'SAVED_DATA')
assert.equal(regroup.creditsCharged, 0)
assert.equal(regroup.data.parentResearchRunId, res.id)
assert.equal(regroup.data.windowStart, res.data.windowStart)

const opts = await studio.videoReferenceOptions(p.id, null)
assert.ok(opts.videos.every((v, i, a) => i === 0 || Number(a[i - 1].views) >= Number(v.views)), 'references by views')
const none = { searchRunId: null, referenceVideoId: null, researchRunId: null, ideaId: null }
await rejects(studio.createVideoTemplate(p.id, { ...none, language: 'en', researchRunId: res.id }), 'VALIDATION_ERROR')
await rejects(studio.createVideoTemplate(p.id, { language: 'en', searchRunId: opts.searchRunId, referenceVideoId: opts.videos[0].providerVideoId, researchRunId: res.id, ideaId: 'I1' }), 'VALIDATION_ERROR')
const fromIdea = await studio.createVideoTemplate(p.id, { ...none, language: 'ro', researchRunId: res.id, ideaId: res.data.ideas[0].id })
assert.equal(fromIdea.data.inspiration!.ideaId, res.data.ideas[0].id)
assert.deepEqual(fromIdea.data.scenes.map((x) => [x.startSecond, x.endSecond]), [[0, 3], [3, 11], [11, 15]])
const fromRef = await studio.createVideoTemplate(p.id, { ...none, language: 'uk', searchRunId: opts.searchRunId, referenceVideoId: opts.videos[0].providerVideoId })
assert.equal(fromRef.data.reference!.providerVideoId, opts.videos[0].providerVideoId)

// Outside a browser the duration is unknown, so the upload is rejected instead of inventing one.
await rejects(api.uploadAudio(new File(['x'], 'a.mp3')), 'VALIDATION_ERROR')
await rejects(studio.renderVideo(p.id, fromRef.id, 'missing-upload', ['a', 'b'], 0, 'mint'), 'VALIDATION_ERROR')

// Guest drafts use their own browser database, separate from the mock.
const guest = await guestProjects.createProject({ title: 'Guest', artist: 'A', tags: [], sourceUrl: 'https://example.com/g', uploadId: null })
assert.equal((await guestProjects.project(guest.id)).title, 'Guest')
await rejects(api.project(guest.id), 'VALIDATION_ERROR')
console.log('mock: ok')
