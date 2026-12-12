// In-browser mock of the ProjectApi (VITE_API=mock): data lives only in this browser's localStorage, with no network
// and no TikTok calls. Numbers are generated; the UI marks them with MockTag and never presents them as live results.
import type { Palette, ProjectApi, ReferenceOptions, VideoStudioApi } from './client'
import { COST } from '../integrations/costs.ts'
import { DomainError } from './errors.ts'
import type {
  AudienceSnapshot, BriefInput, BriefRevision, Budget, CampaignRun, IdeaResearchRun, PlanItem, ResearchData, ResearchIdea, ResearchVideo,
  VideoRender, VideoScript, VideoTemplate, VideoTemplateData, CreateProjectInput, CreatorMatch, DraftRevision, Project, Provenance, SearchRun, VideoSnapshot,
} from './types'

const KEY = 'akva:mock:v1'
const SPEND_LIMIT = 500
const MAX_MINOR = 100_000_000

interface Db {
  projects: Project[]
  /** providerId → internal Creator UUID, stable across searches. */
  creators: Record<string, string>
  charged: number
  uploads: Record<string, { filename: string; duration: number | null }>
}

function read(key: string): Db {
  try {
    const d = JSON.parse(localStorage.getItem(key) ?? 'null')
    if (d && Array.isArray(d.projects)) return { creators: {}, charged: 0, uploads: {}, ...d }
  } catch {
    // Broken JSON starts an empty mock database.
  }
  return { projects: [], creators: {}, charged: 0, uploads: {} }
}

const bad = (message: string) => new DomainError('VALIDATION_ERROR', message)
const now = () => new Date().toISOString()
const uuid = () => crypto.randomUUID()

type Tx = <T>(f: (db: Db) => T) => Promise<T>

/** Operations on one localStorage database: read, change, write only on success, return a copy; the mock adds network delay. */
function localTx(key: string, delay: boolean): Tx {
  return (f) => new Promise((r) => setTimeout(r, delay ? 350 + Math.random() * 450 : 0)).then(() => {
    const db = read(key)
    const out = f(db)
    localStorage.setItem(key, JSON.stringify(db))
    return structuredClone(out)
  })
}
const tx = localTx(KEY, true)

function owned(db: Db, id: string): Project {
  const p = db.projects.find((x) => x.id === id)
  if (!p) throw bad('Project not found.')
  return p
}

function spend(db: Db, credits: number) {
  if (SPEND_LIMIT - db.charged < credits) throw new DomainError('QUOTA_EXCEEDED', `Needs ${credits} credits, ${SPEND_LIMIT - db.charged} available.`)
  db.charged += credits
}

function budget(p: Project, shortlist = p.shortlist): Budget | null {
  if (!p.brief) return null
  const reserveMinor = Math.ceil((p.brief.budgetMinor * p.brief.reserveBps) / 10_000)
  const knownCostsMinor = shortlist.reduce((s, x) => s + (x.rateMinor ?? 0), 0)
  const remainingMinor = p.brief.budgetMinor - reserveMinor - knownCostsMinor
  return {
    currency: 'EUR',
    budgetMinor: p.brief.budgetMinor,
    reserveMinor,
    knownCostsMinor,
    remainingMinor,
    unknownRates: shortlist.filter((x) => x.rateMinor == null).length,
    withinKnownBudget: remainingMinor >= 0,
  }
}

/** Deterministic [0, 1) generator seeded by a string. */
function rng(seed: string) {
  let h = 1779033703
  for (const c of seed) h = Math.imul(h ^ c.charCodeAt(0), 3432918353)
  return () => {
    h = Math.imul(h ^ (h >>> 16), 2246822507)
    h = Math.imul(h ^ (h >>> 13), 3266489909)
    return ((h ^= h >>> 16) >>> 0) / 2 ** 32
  }
}

const prov = (endpoint: string, sourceUrl: string, isCached = false): Provenance => ({
  provider: 'Mock',
  endpoint,
  sourceUrl,
  retrievedAt: now(),
  providerObservedAt: null,
  snapshotId: uuid(),
  isCached,
  isStale: false,
  missingFields: [],
})

const NAMES = ['nova', 'echo', 'lumen', 'vinyl', 'drift', 'pulse', 'mira', 'sonya', 'taras', 'oksana', 'neon', 'raven', 'kalyna', 'zori']
const TAILS = ['beats', 'sound', 'vibes', 'music', 'daily', 'studio', 'club', 'tape']
const FORMULA = 'score = 0.7 × keywordCoverage + 0.3 × min(1, medianEr / 0.10)'
const DAY = 86_400_000

const median = (xs: number[]) => {
  const s = [...xs].sort((a, b) => a - b)
  const m = s.length >> 1
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2
}

/** Creator metrics from a profile: videos, medians and score; a sample under 3 gets INSUFFICIENT_SAMPLE. */
function measure(profile: CreatorMatch['profile'], creatorId: string, keywords: string[], r: () => number, sample: number): Omit<CreatorMatch, 'audienceVerification'> {
  const videos: VideoSnapshot[] = Array.from({ length: sample }, (_, i) => {
    const views = Math.floor(2_000 + r() ** 2 * 900_000)
    const er = 0.01 + r() * 0.11
    const likes = Math.floor(views * er * 0.85)
    const tags = keywords.filter(() => r() < 0.45)
    return {
      providerVideoId: String(7_300_000_000_000_000_000n + BigInt(Math.floor(r() * 1e12))),
      creatorId: profile.providerId,
      url: `${profile.profileUrl}/video/${i}`,
      caption: `${['new drop', 'studio night', 'what do you hear', 'pov: first listen'][i % 4]} ${tags.map((t) => `#${t.replace(/\s+/g, '')}`).join(' ')}`.trim(),
      publishedAt: new Date(Date.now() - Math.floor(r() * 28 + 1) * DAY).toISOString(),
      views: String(views),
      likes: String(likes),
      comments: String(Math.floor(views * er * 0.1)),
      shares: String(Math.floor(views * er * 0.05)),
      provenance: null,
    }
  })
  const text = `${profile.bio} ${videos.map((v) => v.caption).join(' ')}`.toLowerCase()
  const matchedKeywords = keywords.filter((k) => text.includes(k.toLowerCase().replace(/\s+/g, '')) || text.includes(k.toLowerCase()))
  const keywordCoverage = keywords.length ? matchedKeywords.length / keywords.length : 0
  const ers = videos.map((v) => (Number(v.likes) + Number(v.comments) + Number(v.shares)) / Number(v.views))
  const medianEr = ers.length ? median(ers) : null
  const erComponent = Math.min(1, (medianEr ?? 0) / 0.1)
  const dates = videos.map((v) => v.publishedAt!).sort()
  const vp = sample ? prov('/v3/tiktok/profile/videos', `${profile.profileUrl}`) : null
  return {
    creatorId,
    profile,
    videos: videos.map((v) => ({ ...v, provenance: vp })),
    videoProvenance: vp,
    contentFitScore: Math.round((0.7 * keywordCoverage + 0.3 * erComponent) * 1000) / 1000,
    scoreVersion: 'mock-v1',
    scoreBreakdown: { keywordCoverage, matchedKeywords, keywords, erComponent, formula: FORMULA },
    medianEr,
    medianViews: videos.length ? String(median(videos.map((v) => Number(v.views)))) : null,
    sampleSize: sample,
    sampleFrom: dates[0] ?? null,
    sampleTo: dates.at(-1) ?? null,
    warnings: sample < 3 ? ['INSUFFICIENT_SAMPLE'] : [],
    evidenceIds: videos.map((v) => v.providerVideoId),
  }
}

const byScore = (a: CreatorMatch, b: CreatorMatch) => b.contentFitScore - a.contentFitScore || a.profile.providerId.localeCompare(b.profile.providerId)
const verification = (p: Project, creatorId: string) => (p.audiences.some((a) => a.creatorId === creatorId) ? 'PROVIDER_ESTIMATE' : 'UNKNOWN')

function search(db: Db, p: Project, brief: BriefRevision, query: string, seed: string): SearchRun {
  const r = rng(seed)
  const used = new Set<string>()
  const partialErrors: SearchRun['partialErrors'] = []
  const failed = r() < 0.2 ? 4 : -1
  const matches = Array.from({ length: 5 }, (_, i): CreatorMatch => {
    let handle = `${NAMES[Math.floor(r() * NAMES.length)]}.${TAILS[Math.floor(r() * TAILS.length)]}`
    while (used.has(handle)) handle += Math.floor(r() * 10)
    used.add(handle)
    const providerId = String(6_800_000_000_000_000_000n + BigInt(Math.floor(rng(handle)() * 1e15)))
    const creatorId = (db.creators[providerId] ??= uuid())
    const profileUrl = `https://www.tiktok.com/@${handle}`
    const profile = {
      providerId,
      handle,
      displayName: handle.split('.')[0].replace(/^./, (c) => c.toUpperCase()),
      bio: `${brief.genre} · ${brief.keywords.filter(() => r() < 0.5).join(', ') || 'music'} · ${brief.targetCountries[0] ?? ''}`,
      profileUrl,
      followerCount: String(Math.floor(5_000 + r() ** 2 * 2_000_000)),
      provenance: prov('/v1/tiktok/profile', profileUrl),
    }
    if (i === failed) partialErrors.push({ code: 'UPSTREAM_TIMEOUT', message: 'Recent videos did not load in time.', handle })
    const sample = i === failed ? 0 : i === 3 ? 2 : 6
    return { ...measure(profile, creatorId, brief.keywords, r, sample), audienceVerification: verification(p, creatorId) }
  }).sort(byScore)
  const references = matches.flatMap((m) => m.videos).sort((a, b) => Number(b.views) - Number(a.views)).slice(0, 3)
  return {
    id: uuid(),
    query,
    briefRevisionId: brief.id,
    briefVersion: brief.version,
    status: partialErrors.length ? 'PARTIAL' : 'LIVE',
    createdAt: now(),
    creditsCharged: COST.search,
    matches,
    references,
    partialErrors,
    provenance: prov('/v1/tiktok/search/users', `https://www.tiktok.com/search/user?q=${encodeURIComponent(query)}`),
  }
}

function inResults(p: Project, creatorId: string): CreatorMatch {
  for (const s of p.searches) {
    const m = s.matches.find((x) => x.creatorId === creatorId)
    if (m) return m
  }
  throw bad('Creator is not in this project’s search results.')
}

/** Template campaign: the mock runs no model, so it is TEMPLATE_FALLBACK without a model name. Dates count from the brief start. */
function campaign(p: Project, brief: BriefRevision, run: SearchRun, crew: Project['shortlist']): CampaignRun {
  const at = (i: number) => crew[i % crew.length]
  const evidence = run.references.map((v) => v.providerVideoId)
  const tags = brief.keywords.slice(0, 3).map((k) => `#${k.replace(/\s+/g, '')}`).join(' ')
  const kw = brief.keywords[0]
  const videoScripts: VideoScript[] = [
    {
      id: 'S1',
      hook: `“${kw}” in three seconds: the first line of ${p.title} over a close-up`,
      shots: ['0–3 s: close-up, hook line on screen', '3–11 s: the chorus, creator reacts and lip-syncs', '11–15 s: title card with the artist name'],
      caption: `${p.title} by ${p.artist} ${tags}`.trim(),
      evidenceIds: evidence.slice(0, 2),
    },
    {
      id: 'S2',
      hook: `POV: you hear ${p.title} for the first time`,
      shots: ['0–3 s: creator puts on headphones', '3–11 s: reaction on the drop, captions with the lyric', '11–15 s: “sound in the description” pointer'],
      caption: `First listen: ${p.title} ${tags}`.trim(),
      evidenceIds: evidence.slice(1, 3),
    },
  ]
  const day = (n: number) => new Date(Date.parse(`${brief.startDate}T00:00:00Z`) + n * 86_400_000).toISOString().slice(0, 10)
  const item = (dayOffset: number, task: string, creatorId: string | null, scriptId: string | null): PlanItem => ({
    dayOffset, date: day(dayOffset), creatorId, task, scriptId, evidenceIds: scriptId ? videoScripts.find((s) => s.id === scriptId)!.evidenceIds : [],
  })
  const planItems = [
    item(0, `Send the invitation to @${at(0).handle} and agree on the post dates`, at(0).creatorId, null),
    item(1, `@${at(0).handle} posts script S1`, at(0).creatorId, 'S1'),
    item(2, `@${at(1).handle} posts script S2`, at(1).creatorId, 'S2'),
    item(3, 'Reply to comments and repost the best reactions', null, null),
    item(4, `@${at(2).handle} posts script S1 with their own take`, at(2).creatorId, 'S1'),
    item(5, 'Compare views and ER of the first posts', null, null),
    item(6, `Second post from the best-performing creator, script S2`, null, 'S2'),
  ]
  const first = run.matches.find((m) => m.creatorId === crew[0].creatorId)!
  const result: CampaignRun = {
    id: uuid(),
    createdAt: now(),
    status: 'TEMPLATE_FALLBACK',
    model: '',
    error: 'Mock mode: no local model, the template was used.',
    result: {
      briefRevisionId: brief.id,
      searchRunId: run.id,
      strategy: `Seed ${p.title} through ${crew.length} ${crew.length === 1 ? 'creator' : 'creators'} whose recent videos match “${brief.keywords.join(', ')}”, aimed at ${brief.targetCountries.join(', ')}. Two short scripts carry the hook; the week ends with a comparison of the first posts.`,
      planItems,
      videoScripts,
      invitationBody: `Hi ${first.profile.displayName || '@' + first.profile.handle}!\n\nWe are promoting “${p.title}” by ${p.artist} (${brief.genre}) and your videos fit it well. Would you post a short video with the track between ${day(1)} and ${day(6)}? We can share two script ideas and agree on a rate.\n\nThanks!`,
      invitationCreatorId: first.creatorId,
      evidenceIds: evidence,
      assumptions: ['Mock mode: copy is a fixed template, not model output.', 'Dates count from the brief start date.'],
      generationMode: 'TEMPLATE_FALLBACK',
      generationError: 'LLM_UNAVAILABLE',
    },
  }
  p.campaigns.unshift(result)
  return result
}

/** Audio duration from browser metadata; null outside a browser or without metadata. */
function probe(file: File): Promise<number | null> {
  if (typeof Audio === 'undefined') return Promise.resolve(null)
  const url = URL.createObjectURL(file)
  const a = new Audio()
  return new Promise<number | null>((done) => {
    const t = setTimeout(() => done(null), 5000)
    a.onloadedmetadata = () => (clearTimeout(t), done(Number.isFinite(a.duration) ? a.duration : null))
    a.onerror = () => (clearTimeout(t), done(null))
    a.src = url
  }).finally(() => URL.revokeObjectURL(url))
}

const LANGS = ['uk', 'en', 'ro']

function cleanQueries(raw: string[]): string[] {
  const queries = raw.map((q) => q.trim())
  if (!queries.length || queries.length > 3 || queries.some((q) => !q || q.length > 180) || new Set(queries).size !== queries.length) throw bad('Give 1–3 different queries, up to 180 characters each.')
  return queries
}

function checkDays(days: number): void {
  if (days !== 7 && days !== 30) throw bad('Days must be 7 or 30.')
}
const FALLBACK = 'Mock mode: no local model, the template was used.'

function currentBrief(p: Project): BriefRevision {
  if (!p.brief) throw bad('Finish the brief first.')
  return p.brief
}

/** Template ideas built only from existing references: deals the sample into up to 3 groups; shift changes the grouping on regroup. */
function ideasFrom(videos: ResearchVideo[], brief: BriefRevision, shift: number): ResearchIdea[] {
  const groups = Array.from({ length: Math.min(3, videos.length) }, (_, g) => videos.filter((_, i) => (i + shift) % Math.min(3, videos.length) === g).slice(0, 5))
  const angles = ['Reaction to the first listen', 'The story behind one line', 'Duet challenge on the hook']
  return groups.map((refs, g) => {
    const ers = refs.map((v) => v.erView).filter((x): x is number => x != null)
    const known = new Set(refs.map((v) => v.creatorId).filter(Boolean))
    return {
      id: `I${g + 1}`,
      title: angles[(g + shift) % angles.length],
      proposal: `Short vertical video around “${brief.keywords[g % brief.keywords.length]}”, built like the ${refs.length} reference ${refs.length === 1 ? 'video' : 'videos'} in this sample.`,
      hook: ['Wait for the second line', 'Nobody expected this chorus', 'Your turn: finish the line'][(g + shift) % 3],
      score: Math.round((refs.reduce((s, v) => s + v.researchScore, 0) / refs.length) * 10) / 10,
      scoreVersion: 'idea-v1',
      referenceVideos: refs,
      evidenceIds: refs.flatMap((v) => v.evidenceIds),
      sampleSize: refs.length,
      knownCreatorCount: known.size,
      medianEr: ers.length ? median(ers) : null,
      validErSampleSize: ers.length,
      warnings: ers.length < 3 ? ['INSUFFICIENT_SAMPLE'] : [],
    }
  })
}

function research(p: Project, brief: BriefRevision, queries: string[], days: number, language: string): IdeaResearchRun {
  const r = rng(`${queries.join('|')}|${days}|${p.ideaResearchRuns.length}`)
  const end = Date.now()
  const start = end - days * DAY
  const seen = new Map<string, ResearchVideo>()
  const stats = { returnedRecords: 0, duplicateRecords: 0, excludedUnknownDate: 0, excludedOutsideWindow: 0, eligibleUniqueVideos: 0, sampleSize: 0, llmSampleSize: 0, knownCreatorCount: 0, unknownCreatorCount: 0 }
  const queryResults = queries.map((query) => {
    const n = 6 + Math.floor(r() * 5)
    stats.returnedRecords += n
    const provenance = prov('/v1/tiktok/search/keyword', `https://www.tiktok.com/search?q=${encodeURIComponent(query)}`)
    for (let i = 0; i < n; i++) {
      const id = String(7_310_000_000_000_000_000n + BigInt(Math.floor(r() * 40)))
      const known = seen.get(id)
      if (known) {
        stats.duplicateRecords++
        known.matchedQueries.push(query)
        continue
      }
      const age = r() < 0.08 ? null : r() * days * 1.3
      if (age == null) (stats.excludedUnknownDate++)
      else if (age > days) (stats.excludedOutsideWindow++)
      if (age == null || age > days) continue
      const views = Math.floor(500 + r() ** 2 * 3_000_000)
      const tags = brief.keywords.filter(() => r() < 0.4)
      const likes = Math.floor(views * (0.02 + r() * 0.1))
      seen.set(id, {
        providerVideoId: id,
        creatorId: r() < 0.15 ? null : String(6_900_000_000_000 + Math.floor(r() * 1e9)),
        url: `https://www.tiktok.com/@creator/video/${id}`,
        caption: `${['when the beat drops', 'late night session', 'this line hits', 'pov: summer evening'][i % 4]} ${tags.map((t) => `#${t.replace(/\s+/g, '')}`).join(' ')}`.trim(),
        publishedAt: new Date(end - age * DAY).toISOString(),
        views: String(views),
        likes: String(likes),
        comments: String(Math.floor(likes / 12)),
        shares: String(Math.floor(likes / 20)),
        provenance,
        matchedQueries: [query],
        evidenceIds: [provenance.snapshotId],
        evidenceAlias: '',
        ageDays: Math.round(age * 10) / 10,
        researchScore: 0,
        erView: (likes + Math.floor(likes / 12) + Math.floor(likes / 20)) / views,
        scoreBreakdown: { keywordCoverage: brief.keywords.length ? tags.length / brief.keywords.length : 0, matchedKeywords: tags, freshness: 0, relativeLogViews: 0, formula: '' },
      })
    }
    return { query, status: 'API', returnedCount: n, provenance }
  })
  const all = [...seen.values()]
  stats.eligibleUniqueVideos = all.length
  const maxViews = Math.max(0, ...all.map((v) => Number(v.views)))
  const formula = 'researchScore = round(100 × (0.50 × keywordCoverage + 0.25 × freshness + 0.25 × relativeLogViews), 1)'
  for (const v of all) {
    const b = v.scoreBreakdown
    b.freshness = Math.max(0, 1 - v.ageDays / days)
    b.relativeLogViews = maxViews ? Math.log(1 + Number(v.views)) / Math.log(1 + maxViews) : 0
    b.formula = formula
    v.researchScore = Math.round(100 * (0.5 * b.keywordCoverage + 0.25 * b.freshness + 0.25 * b.relativeLogViews) * 10) / 10
  }
  const videos = all.sort((a, b) => b.researchScore - a.researchScore || a.providerVideoId.localeCompare(b.providerVideoId)).slice(0, 30)
  videos.forEach((v, i) => (v.evidenceAlias = `V${String(i + 1).padStart(2, '0')}`))
  stats.sampleSize = videos.length
  stats.llmSampleSize = Math.min(18, videos.length)
  stats.knownCreatorCount = new Set(videos.map((v) => v.creatorId).filter(Boolean)).size
  stats.unknownCreatorCount = videos.filter((v) => !v.creatorId).length
  const empty = videos.length === 0
  const data: ResearchData = {
    ideas: empty ? [] : ideasFrom(videos.slice(0, 18), brief, 0),
    videos,
    stats,
    queryResults,
    partialErrors: [],
    windowStart: new Date(start).toISOString(),
    windowEnd: new Date(end).toISOString(),
    sourceTimeFilter: days === 7 ? 'this-week' : 'this-month',
    scoreFormula: formula,
    scope: 'QUERY_SAMPLE',
    assumptions: ['One snapshot of search results; it does not prove a growing trend.', 'Ideas group captions only; no frames or audio were analysed.', 'Mock mode: ideas are template groups, not model output.'],
    llmOutputValidated: false,
    parentResearchRunId: null,
  }
  return {
    id: uuid(), createdAt: now(), finishedAt: now(), briefRevisionId: brief.id, briefVersion: brief.version, queries, days, language,
    status: empty ? 'EMPTY' : 'LIVE', generationMode: empty ? 'NOT_RUN' : 'TEMPLATE_FALLBACK', model: '', error: empty ? 'INSUFFICIENT_DATA: no eligible videos in the window.' : FALLBACK,
    creditsCharged: queries.length, data,
  }
}

/** Template scenes without a model; the language is the user's explicit choice. */
const SCENES: Record<string, (hook: string, title: string) => [string, string, string, string]> = {
  en: (hook, title) => [hook, `${title}: one line, one feeling`, 'Which line stays with you?', `${title}. Sound in the description.`],
  uk: (hook, title) => [hook, `${title}: один рядок, одне відчуття`, 'Який рядок лишився з тобою?', `${title}. Звук в описі.`],
  ro: (hook, title) => [hook, `${title}: un vers, o emoție`, 'Ce vers îți rămâne în minte?', `${title}. Sunetul e în descriere.`],
}

const PALETTES: Palette[] = ['mint', 'violet', 'sunset']

/** Mock-only video studio: the published backend contract has no template or render operations yet. */
const mockVideo: VideoStudioApi = {
  videoReferenceOptions: (projectId, searchRunId) =>
    tx((db): ReferenceOptions => {
      const p = owned(db, projectId)
      const run = searchRunId ? p.searches.find((s) => s.id === searchRunId) : p.searches[0]
      if (searchRunId && !run) throw bad('Search run not found in this project.')
      if (!run) return { videos: [], sampleSize: 0, rankedSampleSize: 0, rankingMetric: 'VIEWS', scope: 'SAVED_SEARCH_SAMPLE', searchRunId: null }
      const unique = new Map<string, VideoSnapshot>()
      for (const v of [...run.references, ...run.matches.flatMap((m) => m.videos)]) unique.set(v.providerVideoId, v)
      const videos = [...unique.values()].sort((a, b) => (a.views == null ? 1 : 0) - (b.views == null ? 1 : 0) || Number(b.views ?? 0) - Number(a.views ?? 0))
      return { videos, sampleSize: videos.length, rankedSampleSize: videos.filter((v) => v.views != null).length, rankingMetric: 'VIEWS', scope: 'SAVED_SEARCH_SAMPLE', searchRunId: run.id }
    }),

  createVideoTemplate: (projectId, o) =>
    tx((db) => {
      const p = owned(db, projectId)
      const brief = currentBrief(p)
      if (!LANGS.includes(o.language)) throw bad('Language must be uk, en or ro.')
      if ((o.researchRunId == null) !== (o.ideaId == null)) throw bad('Give both researchRunId and ideaId, or neither.')
      if (o.researchRunId && (o.searchRunId || o.referenceVideoId)) throw bad('Use either a research idea or a search reference, not both.')
      let inspiration: VideoTemplateData['inspiration'] = null
      let reference: VideoSnapshot | null = null
      let referenceSampleSize = 0
      if (o.researchRunId) {
        const run = p.ideaResearchRuns.find((x) => x.id === o.researchRunId)
        if (!run) throw bad('Research run not found in this project.')
        if (run.briefRevisionId !== brief.id) throw bad('This research belongs to an older brief.')
        const idea = run.data.ideas.find((x) => x.id === o.ideaId)
        if (!idea) throw bad('Idea not found in this research run.')
        inspiration = { researchRunId: run.id, ideaId: idea.id, title: idea.title, proposal: idea.proposal, hook: idea.hook, evidenceIds: idea.evidenceIds, days: run.days, generationMode: run.generationMode }
      } else if (o.referenceVideoId) {
        const run = o.searchRunId ? p.searches.find((s) => s.id === o.searchRunId) : p.searches[0]
        if (!run) throw bad('Search run not found in this project.')
        const pool = [...run.references, ...run.matches.flatMap((m) => m.videos)]
        reference = pool.find((v) => v.providerVideoId === o.referenceVideoId) ?? null
        if (!reference) throw bad('Reference video is not in this search run.')
        referenceSampleSize = new Set(pool.map((v) => v.providerVideoId)).size
      }
      const [hook, middle, ending, caption] = SCENES[o.language](inspiration?.hook ?? `${brief.keywords[0]}: ${p.title}`, p.title)
      const t: VideoTemplate = {
        id: uuid(), createdAt: now(), briefRevisionId: brief.id, generationMode: 'TEMPLATE_FALLBACK', model: '', error: FALLBACK,
        data: {
          name: inspiration ? inspiration.title : reference ? 'Reference-based template' : 'Own idea',
          durationSeconds: 15, width: 1080, height: 1920, language: o.language as VideoTemplateData['language'],
          scenes: [
            { startSecond: 0, endSecond: 3, text: hook.slice(0, 120), direction: 'Hook: big text over the cover graphic' },
            { startSecond: 3, endSecond: 11, text: middle.slice(0, 120), direction: 'Development: the line that carries the track' },
            { startSecond: 11, endSecond: 15, text: ending.slice(0, 120), direction: 'Question to the viewer' },
          ],
          caption: `${caption} ${brief.keywords.slice(0, 3).map((k) => `#${k.replace(/\s+/g, '')}`).join(' ')}`.trim(),
          reference, referenceSampleSize, referenceScope: reference ? 'SAVED_SEARCH_SAMPLE' : '', inspiration,
          assumptions: ['Text only: the template never saw the reference frames or heard its audio.', 'Mock mode: scenes are a fixed template, not model output.'],
        },
      }
      p.videoTemplates.unshift(t)
      return t
    }),

  renderVideo: (projectId, templateId, uploadId, texts, startSeconds, palette) =>
    tx((db) => {
      const p = owned(db, projectId)
      const t = p.videoTemplates.find((x) => x.id === templateId)
      if (!t) throw bad('Template not found in this project.')
      const upload = db.uploads[uploadId]
      if (!upload) throw bad('Upload not found.')
      if (texts.length !== 3 || texts.some((x) => !x.trim() || x.length > 120)) throw bad('Exactly 3 scene texts, 1–120 characters each.')
      if (!PALETTES.includes(palette)) throw bad('Unknown palette.')
      if (!Number.isFinite(startSeconds) || startSeconds < 0) throw bad('The offset must be 0 or more seconds.')
      if (upload.duration == null) throw bad('The audio duration is unknown; upload the file again.')
      if (upload.duration + 0.02 < startSeconds + 15) throw bad(`The audio is ${upload.duration.toFixed(1)} s; a 15 s clip from ${startSeconds} s does not fit.`)
      const r: VideoRender = {
        id: uuid(), templateId, createdAt: now(), status: 'FAILED', error: 'RENDER_FAILED: mock mode has no video encoder.',
        filename: upload.filename, uploadId, audioDuration: upload.duration,
        config: { texts, palette, startSeconds, durationSeconds: 15, width: 1080, height: 1920, fps: 24, trackTitle: p.title, artist: p.artist },
      }
      p.videoRenders.unshift(r)
      return r
    }),
}

/** Project, brief and source records kept in one browser database; shared by the mock and guest drafts. */
export function localProjects(tx: Tx): Pick<ProjectApi, 'project' | 'createProject' | 'saveBrief'> {
  return {
    project: (id) => tx((db) => owned(db, id)),

    createProject: (input: CreateProjectInput) =>
      tx((db) => {
        const title = input.title.trim()
        const artist = input.artist.trim()
        if (!title || !artist || title.length > 200 || artist.length > 200) throw bad('Title and artist must be 1–200 characters.')
        if (input.tags.length > 15) throw bad('Max 15 tags.')
        if (!!input.sourceUrl === !!input.uploadId) throw bad('Give exactly one: a track link or an uploaded file.')
        if (input.sourceUrl && (!/^https?:\/\//i.test(input.sourceUrl) || input.sourceUrl.length > 2000)) throw bad('The link must be HTTP/HTTPS, up to 2000 characters.')
        if (input.uploadId && (!db.uploads[input.uploadId] || db.projects.some((x) => x.uploadId === input.uploadId))) throw bad('Unknown or already used upload.')
        const p: Project = {
          id: uuid(), title, artist, sourceUrl: input.sourceUrl, uploadId: input.uploadId, filename: input.uploadId ? db.uploads[input.uploadId].filename : null, duration: input.uploadId ? db.uploads[input.uploadId].duration : null,
          tags: input.tags, createdAt: now(), brief: null, briefs: [], shortlist: [], searches: [], audiences: [], campaigns: [], drafts: [], budget: null,
          videoTemplates: [], videoRenders: [], ideaResearchRuns: [],
        }
        db.projects.unshift(p)
        return p
      }),

    saveBrief: (projectId, input: BriefInput) =>
      tx((db) => {
        const p = owned(db, projectId)
        if (!input.genre.trim() || !input.keywords.length || !input.languages.length || !input.targetCountries.length) throw bad('Genre, a keyword, a language and a country are required.')
        if (input.budgetMinor < 0 || input.budgetMinor > MAX_MINOR || input.reserveBps < 0 || input.reserveBps > 10_000) throw bad('Budget or reserve out of range.')
        const rev: BriefRevision = { ...input, id: uuid(), version: (p.brief?.version ?? 0) + 1, createdAt: now() }
        const next = { ...p, brief: rev }
        if (!budget(next)!.withinKnownBudget) throw bad('Current creator rates exceed this budget after reserve.')
        p.briefs.unshift(rev)
        p.brief = rev
        p.budget = budget(p)
        return rev
      }),
  }
}

/** Guest projects without an account: this browser only, no network and no delay. */
export const guestProjects = localProjects(localTx('akva:guest:v1', false))

export const mockApi: ProjectApi = {
  mode: 'mock',
  video: mockVideo,
  ...localProjects(tx),

  uploadAudio: async (file) => {
    const duration = await probe(file)
    return tx((db) => {
      if (file.size > 20 * 1024 * 1024) throw bad('The file is over 20 MiB.')
      if (!/\.(wav|mp3)$/i.test(file.name)) throw bad('Only WAV or MP3.')
      if (duration == null) throw bad('The audio duration could not be read.')
      const uploadId = uuid()
      db.uploads[uploadId] = { filename: file.name, duration }
      return { uploadId, filename: file.name, duration, tags: {} }
    })
  },

  searchCreators: (projectId, rawQuery) =>
    tx((db) => {
      const p = owned(db, projectId)
      const brief = currentBrief(p)
      const query = rawQuery.trim()
      if (!query || query.length > 200) throw bad('Query must be 1–200 characters.')
      const prev = p.searches.find((s) => s.query === query && s.briefRevisionId === brief.id && s.status !== 'FAILED')
      let run: SearchRun
      if (prev) {
        // A cache hit still creates a new run; it charges no credits.
        const cached = (x: Provenance | null) => x && { ...x, isCached: true }
        run = {
          ...structuredClone(prev), id: uuid(), createdAt: now(), status: 'CACHED', creditsCharged: 0, provenance: cached(prev.provenance),
          matches: prev.matches.map((m) => ({ ...m, profile: { ...m.profile, provenance: cached(m.profile.provenance)! }, videoProvenance: cached(m.videoProvenance), audienceVerification: verification(p, m.creatorId) })),
        }
      } else {
        spend(db, COST.search)
        run = search(db, p, brief, query, `${query}|${p.searches.length}`)
      }
      p.searches.unshift(run)
      return run
    }),

  refreshCreatorMetrics: (projectId, searchRunId, creatorId) =>
    tx((db) => {
      const p = owned(db, projectId)
      const src = p.searches.find((s) => s.id === searchRunId)
      const old = src?.matches.find((m) => m.creatorId === creatorId)
      if (!src || !old) throw bad('Creator is not in this search run.')
      const brief = p.briefs.find((b) => b.id === src.briefRevisionId)!
      spend(db, COST.refresh)
      const profile = { ...old.profile, followerCount: String(Math.floor(Number(old.profile.followerCount ?? 5000) * (1 + Math.random() * 0.03))), provenance: prov('/v1/tiktok/profile', old.profile.profileUrl) }
      const fresh = { ...measure(profile, creatorId, brief.keywords, rng(uuid()), 6), audienceVerification: verification(p, creatorId) }
      const run: SearchRun = {
        ...structuredClone(src), id: uuid(), createdAt: now(), status: 'MIXED', creditsCharged: COST.refresh,
        partialErrors: src.partialErrors.filter((e) => e.handle !== old.profile.handle),
        matches: src.matches.map((m) => (m.creatorId === creatorId ? fresh : m)).sort(byScore),
      }
      p.searches.unshift(run)
      return run
    }),

  verifyAudience: (projectId, creatorId, refresh) =>
    tx((db) => {
      const p = owned(db, projectId)
      const m = inResults(p, creatorId)
      const saved = p.audiences.find((a) => a.creatorId === creatorId)
      if (saved && !refresh) return saved
      spend(db, COST.audience)
      const r = rng(uuid())
      const codes = [...new Set([...(p.brief?.targetCountries ?? []), 'US', 'DE', 'GB'])].slice(0, 5)
      let left = 0.6 + r() * 0.3
      const countries = codes
        .map((countryCode) => {
          const share = Math.round(left * (0.3 + r() * 0.4) * 1000) / 1000
          left -= share
          return { countryCode, share }
        })
        .sort((a, b) => b.share - a.share)
      const a: AudienceSnapshot = {
        creatorId, countries, measurementWindow: null, coverage: 'UNKNOWN', completeness: 'PARTIAL', verification: 'PROVIDER_ESTIMATE',
        provenance: prov('/v1/tiktok/user/audience', m.profile.profileUrl),
      }
      p.audiences = [a, ...p.audiences.filter((x) => x.creatorId !== creatorId)]
      return a
    }),

  setShortlist: (projectId, creatorIds) =>
    tx((db) => {
      const p = owned(db, projectId)
      if (new Set(creatorIds).size !== creatorIds.length || creatorIds.length > 3) throw bad('Up to 3 different creators.')
      p.shortlist = creatorIds.map((id) => ({ creatorId: id, handle: inResults(p, id).profile.handle, rateMinor: p.shortlist.find((x) => x.creatorId === id)?.rateMinor ?? null }))
      p.budget = budget(p)
      return p
    }),

  setCreatorRate: (projectId, creatorId, rateMinor) =>
    tx((db) => {
      const p = owned(db, projectId)
      if (!p.shortlist.some((x) => x.creatorId === creatorId)) throw bad('Creator is not on the shortlist.')
      if (rateMinor != null && (!Number.isInteger(rateMinor) || rateMinor < 0 || rateMinor > MAX_MINOR)) throw bad('Rate must be 0–1 000 000 EUR.')
      const shortlist = p.shortlist.map((x) => (x.creatorId === creatorId ? { ...x, rateMinor } : x))
      const b = budget(p, shortlist)
      if (b && !b.withinKnownBudget) throw bad('Rates exceed the budget after reserve.')
      p.shortlist = shortlist
      p.budget = b
      return p
    }),

  generateCampaign: (projectId, searchRunId) =>
    tx((db) => {
      const p = owned(db, projectId)
      const run = p.searches.find((s) => s.id === searchRunId)
      if (!run) throw bad('Search run not found in this project.')
      if (!p.brief || run.briefRevisionId !== p.brief.id) throw bad('This search belongs to an older brief; run a new search first.')
      const crew = p.shortlist.filter((x) => run.matches.some((m) => m.creatorId === x.creatorId))
      if (!crew.length) throw new DomainError('INSUFFICIENT_DATA', 'No shortlisted creator comes from this search.')
      return campaign(p, p.brief, run, crew)
    }),
  ideaResearchPlan: (projectId, rawQueries, days) =>
    tx((db) => {
      const p = owned(db, projectId)
      const brief = currentBrief(p)
      const base = brief.keywords.slice(0, 3).join(' ')
      const suggested = [...new Set([base, `${base} ${brief.genre}`.trim(), `${base} pov`].map((q) => q.slice(0, 180)))].slice(0, 3)
      const queries = rawQueries.length ? cleanQueries(rawQueries) : suggested
      checkDays(days)
      return { queries, maxQueries: 3, estimatedCredits: queries.length, maxVideos: 30, availableToSpend: SPEND_LIMIT - db.charged }
    }),

  runIdeaResearch: (projectId, rawQueries, days) =>
    tx((db) => {
      const p = owned(db, projectId)
      const brief = currentBrief(p)
      const queries = cleanQueries(rawQueries)
      checkDays(days)
      spend(db, queries.length)
      const run = research(p, brief, queries, days, 'en')
      p.ideaResearchRuns.unshift(run)
      return run
    }),

  regroupIdeaResearch: (projectId, researchRunId) =>
    tx((db) => {
      const p = owned(db, projectId)
      const src = p.ideaResearchRuns.find((x) => x.id === researchRunId)
      if (!src || src.status === 'FAILED' || !src.data.videos.length) throw bad('A completed research run with saved videos is required.')
      const brief = p.briefs.find((b) => b.id === src.briefRevisionId)!
      const shift = p.ideaResearchRuns.filter((x) => x.data.parentResearchRunId === src.id).length + 1
      const run: IdeaResearchRun = {
        ...structuredClone(src), id: uuid(), createdAt: now(), finishedAt: now(), status: 'SAVED_DATA', generationMode: 'TEMPLATE_FALLBACK', model: '', error: FALLBACK, creditsCharged: 0,
      }
      run.data = { ...run.data, ideas: ideasFrom(run.data.videos.slice(0, 18), brief, shift), scope: 'SAVED_DATA', parentResearchRunId: src.id }
      p.ideaResearchRuns.unshift(run)
      return run
    }),

  saveOutreachDraft: (projectId, creatorId, body) =>
    tx((db) => {
      const p = owned(db, projectId)
      inResults(p, creatorId)
      if (!body.trim() || body.length > 4000) throw bad('The draft must be 1–4000 characters.')
      const d: DraftRevision = { id: uuid(), creatorId, body, createdAt: now() }
      p.drafts.unshift(d)
      return d
    }),
}
