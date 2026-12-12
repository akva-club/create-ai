// Типи за 05-api-contract.md (SDL + JSON-форми). Після CONTRACT_READY звірити з contracts/types.ts.
// Лічильники — decimal strings (не Number), гроші — Int minor units EUR, ID — UUID strings.

export type DecimalString = string

export interface Provenance {
  provider: string
  endpoint: string
  sourceUrl: string
  retrievedAt: string
  providerObservedAt: string | null
  snapshotId: string
  isCached: boolean
  isStale: boolean
  missingFields: string[]
}

export interface CreateProjectInput {
  title: string
  artist: string
  tags: string[]
  sourceUrl: string | null
  uploadId: string | null
}

export interface BriefInput {
  freeText: string
  genre: string
  keywords: string[]
  languages: string[]
  targetCountries: string[]
  targetRegion: string
  budgetMinor: number
  reserveBps: number
  startDate: string
}

export interface BriefRevision extends BriefInput {
  id: string
  version: number
  createdAt: string
}

export interface CreatorSnapshot {
  providerId: string
  handle: string
  displayName: string
  bio: string
  profileUrl: string
  followerCount: DecimalString | null
  provenance: Provenance
}

export interface VideoSnapshot {
  providerVideoId: string
  creatorId: string | null
  url: string
  caption: string
  publishedAt: string | null
  views: DecimalString | null
  likes: DecimalString | null
  comments: DecimalString | null
  shares: DecimalString | null
  provenance: Provenance | null
}

export interface ContentScoreBreakdown {
  keywordCoverage: number
  matchedKeywords: string[]
  keywords: string[]
  erComponent: number
  formula: string
}

export interface CreatorMatch {
  creatorId: string
  profile: CreatorSnapshot
  videos: VideoSnapshot[]
  videoProvenance: Provenance | null
  contentFitScore: number
  scoreVersion: string
  scoreBreakdown: ContentScoreBreakdown
  medianEr: number | null
  medianViews: DecimalString | null
  sampleSize: number
  sampleFrom: string | null
  sampleTo: string | null
  warnings: string[]
  audienceVerification: 'UNKNOWN' | 'PROVIDER_ESTIMATE' | string
  evidenceIds: string[]
}

export interface DomainPartialError {
  code: string
  message: string
  handle?: string
  query?: string
}

export type RunStatus = 'RUNNING' | 'LIVE' | 'CACHED' | 'EMPTY' | 'PARTIAL' | 'MIXED' | 'FAILED' | 'SAVED_DATA'
export type GenerationMode = 'NOT_RUN' | 'OLLAMA' | 'TEMPLATE_FALLBACK'

export interface SearchRun {
  id: string
  query: string
  briefRevisionId: string
  briefVersion: number
  status: RunStatus | string
  createdAt: string
  creditsCharged: number
  matches: CreatorMatch[]
  references: VideoSnapshot[]
  partialErrors: DomainPartialError[]
  provenance: Provenance | null
}

export interface CountryShare {
  countryCode: string
  share: number
}

export interface AudienceSnapshot {
  creatorId: string
  countries: CountryShare[]
  measurementWindow: string | null
  coverage: string
  completeness: string
  verification: string
  provenance: Provenance
}

export interface ShortlistItem {
  creatorId: string
  handle: string
  rateMinor: number | null
}

export interface Budget {
  currency: string
  budgetMinor: number
  reserveMinor: number
  knownCostsMinor: number
  remainingMinor: number
  unknownRates: number
  withinKnownBudget: boolean
}

export interface PlanItem {
  dayOffset: number
  date: string
  creatorId: string | null
  task: string
  scriptId: string | null
  evidenceIds: string[]
}

export interface VideoScript {
  id: string
  hook: string
  shots: string[]
  caption: string
  evidenceIds: string[]
}

export interface CampaignResult {
  briefRevisionId: string
  searchRunId: string
  strategy: string
  planItems: PlanItem[]
  videoScripts: VideoScript[]
  invitationBody: string
  invitationCreatorId: string | null
  evidenceIds: string[]
  assumptions: string[]
  generationMode: GenerationMode | string
  generationError: string
}

export interface CampaignRun {
  id: string
  createdAt: string
  status: 'RUNNING' | 'OLLAMA' | 'TEMPLATE_FALLBACK' | 'FAILED' | string
  model: string
  error: string
  result: CampaignResult | null
}

export interface DraftRevision {
  id: string
  creatorId: string
  body: string
  createdAt: string
}

export interface ResearchVideo extends VideoSnapshot {
  provenance: Provenance
  matchedQueries: string[]
  evidenceIds: string[]
  evidenceAlias: string
  ageDays: number
  researchScore: number
  erView: number | null
  scoreBreakdown: {
    keywordCoverage: number
    matchedKeywords: string[]
    freshness: number
    relativeLogViews: number
    formula: string
  }
}

export interface ResearchIdea {
  id: string
  title: string
  proposal: string
  hook: string
  score: number
  scoreVersion: 'idea-v1'
  referenceVideos: ResearchVideo[]
  evidenceIds: string[]
  sampleSize: number
  knownCreatorCount: number
  medianEr: number | null
  validErSampleSize: number
  warnings: string[]
}

export interface ResearchData {
  ideas: ResearchIdea[]
  videos: ResearchVideo[]
  stats: {
    returnedRecords: number
    duplicateRecords: number
    excludedUnknownDate: number
    excludedOutsideWindow: number
    eligibleUniqueVideos: number
    sampleSize: number
    llmSampleSize: number
    knownCreatorCount: number
    unknownCreatorCount: number
  }
  queryResults: {
    query: string
    status: string
    returnedCount: number
    provenance: Provenance | null
  }[]
  partialErrors: DomainPartialError[]
  windowStart: string
  windowEnd: string
  sourceTimeFilter: 'this-week' | 'this-month'
  scoreFormula: string
  scope: 'QUERY_SAMPLE' | 'SAVED_DATA'
  assumptions: string[]
  llmOutputValidated: boolean
  parentResearchRunId: string | null
}

export interface IdeaResearchRun {
  id: string
  createdAt: string
  finishedAt: string | null
  briefRevisionId: string
  briefVersion: number
  queries: string[]
  days: number
  language: string
  status: RunStatus | string
  generationMode: GenerationMode | string
  model: string
  error: string
  creditsCharged: number
  data: ResearchData
}

export interface TemplateInspiration {
  researchRunId: string
  ideaId: string
  title: string
  proposal: string
  hook: string
  evidenceIds: string[]
  days: number
  generationMode: string
}

export interface VideoTemplateData {
  name: string
  durationSeconds: 15
  width: 1080
  height: 1920
  language: 'uk' | 'en' | 'ro'
  scenes: { startSecond: number; endSecond: number; text: string; direction: string }[]
  caption: string
  reference: VideoSnapshot | null
  referenceSampleSize: number
  referenceScope: string
  inspiration: TemplateInspiration | null
  assumptions: string[]
}

export interface VideoTemplate {
  id: string
  createdAt: string
  briefRevisionId: string
  generationMode: GenerationMode | string
  model: string
  error: string
  data: VideoTemplateData
}

export type Palette = 'mint' | 'violet' | 'sunset'

export interface VideoRenderConfig {
  texts: string[]
  palette: Palette
  startSeconds: number
  durationSeconds: 15
  width: 1080
  height: 1920
  fps: 24
  trackTitle: string
  artist: string
}

export interface VideoRender {
  id: string
  templateId: string
  createdAt: string
  status: 'RENDERING' | 'READY' | 'FAILED' | string
  config: VideoRenderConfig
  error: string
  fileUrl: string | null
  filename: string
  uploadId: string
  audioDuration: number | null
}

export interface Project {
  id: string
  title: string
  artist: string
  sourceUrl: string | null
  uploadId: string | null
  filename: string | null
  duration: number | null
  tags: string[]
  createdAt: string
  brief: BriefRevision | null
  briefs: BriefRevision[]
  shortlist: ShortlistItem[]
  searches: SearchRun[]
  audiences: AudienceSnapshot[]
  campaigns: CampaignRun[]
  drafts: DraftRevision[]
  budget: Budget | null
  videoTemplates: VideoTemplate[]
  videoRenders: VideoRender[]
  ideaResearchRuns: IdeaResearchRun[]
}

export interface QuotaStatus {
  creditsCharged: number
  creditsCommitted: number
  creditsRemaining: number | null
  spendLimit: number
  demoReserve: number
  availableToSpend: number
  unresolvedCalls: number
}

export interface ResearchPlan {
  queries: string[]
  maxQueries: number
  estimatedCredits: number
  maxVideos: number
  availableToSpend: number
}

export interface ReferenceOptions {
  videos: VideoSnapshot[]
  sampleSize: number
  rankedSampleSize: number
  rankingMetric: 'VIEWS'
  scope: 'SAVED_SEARCH_SAMPLE'
  searchRunId: string | null
}

export interface ProjectHistory {
  briefs: BriefRevision[]
  searches: SearchRun[]
  campaigns: CampaignRun[]
  drafts: DraftRevision[]
  audiences: AudienceSnapshot[]
  ideaResearchRuns: IdeaResearchRun[]
  videoTemplates: VideoTemplate[]
  videoRenders: VideoRender[]
}

export interface Health {
  status: 'OK' | 'ERROR'
  database: 'CONNECTED' | 'UNAVAILABLE'
  provider?: string
  liveData?: 'CONFIGURED' | 'LIVE_DATA_BLOCKED'
  liveSearchVerified?: boolean
  audienceVerified?: boolean
  llm?: 'READY' | 'MODEL_MISSING' | 'UNAVAILABLE'
  model?: string
  llmGenerationVerified?: boolean
  quota?: QuotaStatus
}

export type ErrorCode =
  | 'AUTH_REQUIRED' | 'CSRF_FAILED' | 'VALIDATION_ERROR' | 'PROVIDER_NOT_CONFIGURED'
  | 'QUOTA_EXCEEDED' | 'RATE_LIMITED' | 'UPSTREAM_TIMEOUT' | 'UPSTREAM_UNAVAILABLE'
  | 'SCHEMA_CHANGED' | 'INSUFFICIENT_DATA' | 'LLM_UNAVAILABLE' | 'OPERATION_IN_PROGRESS'
  | 'RENDER_FAILED' | 'NOT_IMPLEMENTED'
