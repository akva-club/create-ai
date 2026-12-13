// Isolated card-summary regression cases; these fixtures never enter the application runtime.
import assert from 'node:assert/strict'
import type { BriefRevision, CreatorMatch, IdeaResearchRun, Project, Provenance, VideoTemplate } from '../src/api/types.ts'
import { invitationFor } from '../src/outreach/invitation.ts'
import { creatorResults, splitTopics } from '../src/creators/results.ts'
import { budget, creators, marketing, plan, video } from '../src/board/summary.ts'
import { planDate, planPeriod, postCount, planSources, planResearch } from '../src/campaigns/planning.ts'

const at = '2027-01-10T10:00:00Z'
const value = (tiles: [string, string][], key: string): string | undefined => tiles.find(([label]) => label === key)?.[1]
const provenance: Provenance = {
  provider: 'Fixture', endpoint: '/fixture', sourceUrl: 'https://example.com/fixture',
  retrievedAt: at, providerObservedAt: null, snapshotId: 'snapshot-1',
  isCached: false, isStale: false, missingFields: [],
}

/** Supply a typed saved creator without implementing any provider or project operations. */
function creator(creatorId: string): CreatorMatch {
  return {
    creatorId, profile: { providerId: creatorId, handle: creatorId, displayName: creatorId,
      bio: '', profileUrl: `https://example.com/${creatorId}`, followerCount: null, followingCount: null,
      likeCount: null, verified: null, avatarUrl: null, provenance },
    videos: [], videoProvenance: provenance, contentFitScore: 0, scoreVersion: 'content-v1',
    scoreBreakdown: { keywordCoverage: 0, matchedKeywords: [], keywords: [], erComponent: 0, formula: '' },
    medianEr: null, medianViews: null, sampleSize: 0, sampleFrom: null, sampleTo: null,
    warnings: ['INSUFFICIENT_SAMPLE'], audienceVerification: 'NOT_VERIFIED', evidenceIds: [], inactive: false, matchedDirections: [], sourceVideoId: null,
  }
}

const brief: BriefRevision = {
  id: 'brief-1', actions: null, version: 1, createdAt: at, freeText: '', genre: 'Indie', keywords: ['indie'],
  languages: ['en'], targetCountries: ['GB'], targetRegion: '', budgetMinor: 100_000,
  reserveBps: 1_000, startDate: '2027-01-10',
}
let project: Project = {
  id: 'project-1', title: 'Song', artist: 'Artist', sourceUrl: 'https://example.com/track',
  uploadId: null, filename: null, duration: null, tags: [], createdAt: at, brief: null,
  briefs: [], shortlist: [], searches: [], audiences: [], campaigns: [], drafts: [], budget: null,
  videoTemplates: [], videoRenders: [], ideaResearchRuns: [],
}

assert.deepEqual(creators(null), { tiles: [['Searches', '0'], ['Latest', '—'], ['Shortlist', '0/3']], peek: ['No searches yet', 'a brief comes first'] })
assert.deepEqual(plan(null).peek, ['No content plan yet', 'missing: brief'])
assert.deepEqual(budget(null).tiles, [['Budget', '—'], ['Remaining', '—'], ['Unknown rates', '0']])
assert.deepEqual(video(null).peek, ['No research yet', 'start with the brief'])
assert.deepEqual(marketing(), { tiles: [['Channels', '0'], ['Scheduled', '0'], ['Results', '—']], peek: ['Nothing planned yet', 'it starts from the brief'] })
assert.deepEqual(creators(project).peek, ['No searches yet', 'a brief comes first'])
assert.deepEqual(plan(project).peek, ['No content plan yet', 'missing: brief'])

project = { ...project, brief, briefs: [brief], budget: {
  version: 'budget-1', plan: null, currency: 'EUR', budgetMinor: 100_000, reserveMinor: 10_000, knownCostsMinor: 0,
  remainingMinor: 90_000, unknownRates: 0, withinKnownBudget: true,
} }
assert.deepEqual(creators(project).peek, ['No searches yet', 'run the first search'])
assert.deepEqual(plan(project).peek, ['No content plan yet', 'ready to generate from the brief'])
assert.deepEqual(planSources(project), [])
const proposal = { ...brief, actions: {
  creators: 'Find live performers.', plan: 'Start with the chorus.', budget: 'Reserve editing costs.',
  video: 'Film a live take.', marketing: 'Reach independent music blogs.',
} }
assert.equal(creators(project, proposal).peek[1], proposal.actions.creators)
assert.equal(plan(project, proposal).peek[1], proposal.actions.plan)
assert.equal(budget(project, proposal).peek[1], proposal.actions.budget)
assert.equal(video(project, proposal).peek[1], proposal.actions.video)
assert.equal(marketing(project, proposal).peek[1], proposal.actions.marketing)
assert.deepEqual(budget(project).tiles, [['Budget', '1,000.00 EUR'], ['Remaining', '900.00 EUR'], ['Unknown rates', '0']])
assert.deepEqual(budget(project).peek, ['Within budget', 'reserve 100.00 EUR'])

project = { ...project, searches: [{
  id: 'search-1', query: 'indie', briefRevisionId: brief.id, briefVersion: 1, status: 'LIVE',
  createdAt: at, creditsCharged: 0, matches: [creator('creator-1'), creator('creator-2')],
  references: [], partialErrors: [], provenance, excluded: [], discovery: null,
}], shortlist: [
  { included: true, posts: 1, deadline: null, quoteMinor: null, paymentStatus: 'Planned', creatorId: 'creator-1', handle: 'creator-1', rateMinor: 30_000 },
  { included: true, posts: 1, deadline: null, quoteMinor: null, paymentStatus: 'Planned', creatorId: 'creator-2', handle: 'creator-2', rateMinor: null },
], budget: { ...project.budget!, knownCostsMinor: 30_000, remainingMinor: 60_000, unknownRates: 1 } }
const cards = creators(project)
assert.equal(value(cards.tiles, 'Searches'), '1')
assert.equal(value(cards.tiles, 'Latest'), '2 qualified')
assert.equal(value(cards.tiles, 'Shortlist'), '2/3')
assert.equal(cards.peek[0], '“indie”')
assert.equal(value(budget(project).tiles, 'Remaining'), '600.00 EUR')
assert.equal(value(budget(project).tiles, 'Unknown rates'), '1')
assert.deepEqual(plan(project).peek, ['No content plan yet', 'ready to generate from the brief'])
const search = project.searches[0]
const past = { ...search, matches: [
  { ...creator('inactive'), inactive: true },
  { ...creator('unavailable'), videoProvenance: null },
] }
assert.equal(creatorResults(past).excluded.length, 2)
assert.equal(value(creators({ ...project, searches: [past] }).tiles, 'Latest'), '0 qualified')
assert.deepEqual(splitTopics(' night   drive , city lights, '), ['night drive', 'city lights'])
const history = [
  { ...search, id: 'old', briefRevisionId: 'earlier-brief' },
  { ...search, id: 'running', status: 'RUNNING' },
  { ...search, id: 'failed', status: 'FAILED' },
  { ...search, id: 'unverified', provenance: null },
  search, { ...search, id: 'cached', status: 'CACHED' },
]
const sources = planSources({ ...project, searches: history })
assert.deepEqual(sources.map(({ search }) => search.id), ['search-1', 'cached'])
assert.deepEqual(sources[0].recipients, project.shortlist)
assert.deepEqual(planSources({ ...project, shortlist: project.shortlist.map(row => ({ ...row, included: false })) }), [])
const savedBudget = { ...project.budget!, plan: {
  creators: 50, ads: 20, production: 20, promo: 10, expenses: [], adCpmMinor: null, soundBps: null, streamBps: null,
} }
assert.equal(budget({ ...project, budget: savedBudget }, proposal).peek[0], 'Balanced')
assert.deepEqual(planSources({ ...project, searches: history, shortlist: [] }), [])
const references = [{ providerVideoId: 'ref', creatorId: null, url: 'https://example.com/ref',
  coverUrl: null, caption: 'An outdoor performance.', publishedAt: at, views: null, likes: null, comments: null, shares: null, provenance }]
const referenceOnly = { ...search, references, matches: [], status: 'EMPTY' }
assert.deepEqual(planSources({ ...project, searches: [referenceOnly] }), [{ search: referenceOnly, recipients: [] }])
assert.deepEqual(planSources({ ...project, brief: null }), [])
assert.equal(history.length, 6)
assert.equal(planDate('2028-02-28', 2), '2028-03-01')
assert.equal(planDate('2027-12-31', 1), '2028-01-01')
assert.equal(postCount(7, 3), 3)
assert.equal(postCount(14, 5), 10)
assert.equal(postCount(30, 3), 13)
assert.equal(postCount(30, 7), 30)
assert.deepEqual(planSources({ ...project, shortlist: project.shortlist.map(person => ({ ...person, included: false })) }), [])

project = { ...project, campaigns: [{
  id: 'campaign-1', createdAt: at, status: 'READY', model: 'fixture-model', error: '', result: {
    briefRevisionId: brief.id, searchRunId: 'search-1', strategy: 'Fixture strategy.', options: null, revision: null, marketingUsed: null, learning: null, targetPosts: null,
    planItems: Array.from({ length: 7 }, (_, dayOffset) => ({ dayOffset,
      date: `2027-01-${10 + dayOffset}`, creatorId: 'creator-1', task: 'Fixture task.',
      scriptId: 'script-1', evidenceIds: [], status: null, direction: null, researchIdeaId: null, metric: null, observation: null, locked: null, videoUrl: null, })),
    videoScripts: ['script-1', 'script-2'].map((id) => ({ id, hook: 'Fixture hook.', alternateHook: null, cta: null, hypothesis: null, shots: [], caption: '', evidenceIds: [] })),
    invitationBody: null, invitationCreatorId: null, evidenceIds: [], assumptions: [],
    generationMode: 'OLLAMA', generationError: '',
  },
}] }
assert.deepEqual(plan(project).tiles, [['Days', '7'], ['Posts', '7'], ['Scripts', '2']])
assert.equal(plan(project).peek[0], 'Plan generated')
const campaign = project.campaigns[0]
const greeting = 'Hello, @creator-1!\n\nYou are invited.'
const invitations = {
  drafts: [{ id: 'other', createdAt: at, creatorId: 'creator-2', body: 'Other invitation' }],
  campaigns: [{ ...campaign, result: { ...campaign.result!, invitationCreatorId: 'creator-1', invitationBody: greeting } }],
}
assert.deepEqual(invitationFor(invitations, 'creator-1'), { revisions: [], savedBody: '', initialBody: greeting })
assert.equal(invitationFor(invitations, 'creator-2').initialBody, 'Other invitation')
assert.equal(invitationFor(invitations, 'creator-3').initialBody, '')
invitations.drafts.unshift(
  { id: 'latest', createdAt: at, creatorId: 'creator-1', body: '  My edit  ' },
  { id: 'earlier', createdAt: at, creatorId: 'creator-1', body: 'Original edit' },
)
const edited = invitationFor(invitations, 'creator-1')
assert.deepEqual(edited.revisions.map(draft => draft.id), ['latest', 'earlier'])
assert.equal(edited.initialBody, '  My edit  ')
assert.equal(edited.savedBody, edited.initialBody)
assert.equal(invitationFor(project, 'creator-1').initialBody, '')
const archived = campaign.result!
assert.deepEqual(planPeriod({ ...archived, planItems: [archived.planItems[2], archived.planItems[6]] }),
  { first: '2027-01-10', length: 7 }, 'Archived schedules retain open days before and between posts.')
assert.equal(planPeriod({ ...archived, planItems: [] }), null)
const draft = { ...campaign, status: 'DRAFT', result: { ...campaign.result!, targetPosts: 14 } }
assert.equal(value(plan({ ...project, campaigns: [draft] }).tiles, 'Posts'), '7/14')
const doubled = { ...campaign, result: { ...campaign.result!, planItems: campaign.result!.planItems.flatMap((item) => [item, item]) } }
assert.deepEqual(plan({ ...project, campaigns: [doubled] }).tiles.slice(0, 2), [['Days', '7'], ['Posts', '14']], 'Two posts on one day count as one day.')
const failed = { ...campaign, status: 'FAILED', result: null }
assert.deepEqual(plan({ ...project, campaigns: [failed] }).tiles, [['Days', '0'], ['Posts', '0'], ['Scripts', '0']])
assert.equal(plan({ ...project, campaigns: [failed] }).peek[0], 'Failed')
const over = { ...project.budget!, knownCostsMinor: 120_000, remainingMinor: -30_000, withinKnownBudget: false }
assert.deepEqual(budget({ ...project, budget: over }).peek, ['Over budget', 'known costs 1,200.00 EUR'])

const research: IdeaResearchRun = {
  id: 'research-1', createdAt: at, finishedAt: at, briefRevisionId: brief.id, briefVersion: 1,
  queries: ['indie'], days: 7, language: 'en', status: 'SAVED_DATA', generationMode: 'NOT_RUN',
  model: '', error: '', creditsCharged: 0, data: {
    ideas: [], videos: [], stats: { returnedRecords: 0, duplicateRecords: 0, excludedUnknownDate: 0,
      excludedOutsideWindow: 0, eligibleUniqueVideos: 0, sampleSize: 0, llmSampleSize: 0,
      knownCreatorCount: 0, unknownCreatorCount: 0 }, queryResults: [], partialErrors: [],
    windowStart: at, windowEnd: at, sourceTimeFilter: 'this-week', scoreFormula: '',
    scope: 'SAVED_DATA', assumptions: [], llmOutputValidated: false, parentResearchRunId: null,
  },
}
project = { ...project, ideaResearchRuns: [research] }
assert.deepEqual(planResearch(project), [])
assert.deepEqual(video(project).tiles, [['Research', '1'], ['Videos', '0'], ['Ideas', '0']])
const template: VideoTemplate = {
  id: 'template-1', createdAt: at, briefRevisionId: brief.id, generationMode: 'NOT_RUN', model: '', error: '',
  data: { name: 'Historical template fixture', durationSeconds: 15, width: 1080, height: 1920,
    language: 'en', scenes: [], caption: '', reference: null, referenceSampleSize: 0,
    referenceScope: 'SAVED_SEARCH_SAMPLE', inspiration: null, assumptions: [] },
}
project = { ...project, videoTemplates: [template] }
assert.deepEqual(video(project).tiles, [['Research', '1'], ['Templates', '1'], ['Renders', '0']])
assert.deepEqual(video(project).peek, ['1 template', 'no render yet'])
const render: Project['videoRenders'][number] = {
  id: 'render-1', templateId: template.id, createdAt: '2027-01-12T10:00:00Z', status: 'READY',
  config: { texts: ['Fixture text'], palette: 'mint', startSeconds: 0, durationSeconds: 15,
    width: 1080, height: 1920, fps: 24, trackTitle: project.title, artist: project.artist },
  error: '', filename: 'fixture.mp4', uploadId: 'upload-1', audioDuration: 30,
}
assert.deepEqual(video({ ...project, videoRenders: [render] }).peek, ['Render Ready', '12/01/2027'])
console.log('summary: ok')
