import assert from 'node:assert/strict'
import type { CreatorPackageInput } from '../src/api/types.ts'
import { allocate, categories, cost, draftFor, presets, redistribute, strategy, summarize, timeline, type Draft } from '../src/creators/budget/planner.ts'
import { forecast, optimize, type Evidence, type Goal } from '../src/creators/budget/forecast.ts'

const brief = {
  genre: 'Indie', freeText: 'A new release', languages: ['en'], keywords: ['indie'],
  targetCountries: ['GB'], targetRegion: '', startDate: '2026-12-30', budgetMinor: 1001, reserveBps: 1000,
}
const preview = draftFor(brief)
const priced = draftFor({ ...brief, budgetMinor: 43000, estimate: {
  postsPerMarket: 2, postCapMinor: 15000, productionMinor: 5700, promotionMinor: 3000,
  rationale: 'Compare two formats in one market.',
} })
assert.equal(summarize(priced).available, 38700)
assert.ok(summarize(priced).limits.creators >= 30000)
assert.equal(categories.reduce((sum, key) => sum + priced.plan[key], 0), 100)
assert.equal(strategy(preview.plan), 'Organic first')
assert.equal(summarize(preview).reserve, 101)
assert.equal(summarize({ ...preview, reserveBps: 10000 }).available, 0)
assert.equal(summarize({ ...preview, budgetMinor: 0 }).remaining, 0)

for (const preset of Object.values(presets)) {
  for (const key of categories) {
    for (const share of [0, 1, 25, 99, 100]) {
      const updated = redistribute(preset, key, share)
      assert.equal(updated[key], share)
      assert.equal(Object.values(updated).reduce((a, b) => a + b), 100)
      for (const total of [0, 1, 9, 901, 100000000]) {
        const cents = Object.values(allocate(updated, total))
        assert.ok(cents.every(n => Number.isInteger(n) && n >= 0))
        assert.equal(cents.reduce((a, b) => a + b), total)
      }
    }
  }
}
assert.deepEqual(allocate(presets.Balanced, 901), { creators: 450, ads: 180, production: 180, promo: 91 })

const one: CreatorPackageInput = {
  creatorId: 'one', included: true, quoteMinor: 200, rateMinor: 100, posts: 2,
  deadline: '2027-01-02', paymentStatus: 'Planned',
}
const two: CreatorPackageInput = { ...one, creatorId: 'two', rateMinor: null, posts: 1, paymentStatus: 'Quoted' }
const three: CreatorPackageInput = { ...one, creatorId: 'three', rateMinor: null, quoteMinor: null }
const draft: Draft = {
  ...preview,
  packages: [one, two, three],
  plan: { ...preview.plan, ...presets.Balanced, soundBps: 200, streamBps: 100,
    expenses: [{ title: 'Studio', day: 1, category: 'production', amountMinor: 125, status: 'Paid' }] },
}
assert.equal(cost({ ...one, rateMinor: 0 }), 0)
const totals = summarize(draft)
assert.deepEqual(totals.byStatus, { Planned: 100, Quoted: 200, Committed: 0, Paid: 125 })
assert.equal(totals.unknown, 1)
assert.equal(totals.remaining, 475)
assert.deepEqual(totals.issues, [])
const days = timeline(brief.startDate, draft, totals)
assert.equal(days[3].date, '2027-01-02')
assert.equal(days.reduce((n, day) => n + day.amount, 0), totals.available)
assert.ok(summarize({ ...draft, packages: [{ ...one, rateMinor: 451 }] }).issues.length)
assert.ok(summarize({ ...draft, packages: [{ ...one, included: false, paymentStatus: 'Paid' }] }).issues.length)
assert.ok(summarize({ ...draft, packages: [{ ...three, paymentStatus: 'Quoted' }] }).issues.length)

const data: Evidence = new Map([
  ['one', { sample: [10, 50, 100, 150, 300], medianViews: '100', medianEr: 0.05, contentFitScore: 90, targetShare: 0.3, followers: '7000' }],
  ['two', { sample: [300], medianViews: '300', medianEr: 0.1, contentFitScore: 60, targetShare: 0.7, followers: '130000' }],
])
const pick = (goal: Goal, smallOnly = false): string[] | undefined =>
  optimize(draft.packages, data, 200, goal, smallOnly)?.filter(row => row.included).map(row => row.creatorId)
assert.deepEqual(pick('Reach'), ['two'])
assert.deepEqual(pick('Reach', true), ['one'])
assert.deepEqual(pick('Audience fit'), ['two'])
assert.deepEqual(pick('Content fit'), ['one'])
assert.deepEqual(pick('Value'), ['one'])
assert.equal(optimize([three], data, 500, 'Reach'), null)
assert.equal(optimize([{ ...one, paymentStatus: 'Paid' }], data, 99, 'Reach'), null)
assert.deepEqual(optimize([{ ...one, paymentStatus: 'Paid' }, two], data, 200, 'Reach')?.map(r => r.included), [true, false])
assert.ok(forecast(draft, data).every(s => s.views === null))
const scenarios = forecast({ ...draft, packages: [one] }, data)
assert.deepEqual(scenarios.map(s => s.views), [100, 200, 300])
assert.deepEqual(scenarios[1], { label: 'Median', views: 200, cpm: 500, engagements: 10, soundUses: 4, costPerUse: 25, streams: 2 })
assert.deepEqual(forecast({ ...draft, packages: [two] }, data).map(s => s.views), [null, 300, null])
assert.equal(forecast({ ...preview, packages: [one] }, data)[1].streams, null)
console.log('budget: ok')
