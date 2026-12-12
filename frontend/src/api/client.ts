import { DomainError } from './errors'
import { parseConversation, parseConversationList, parseDraftResponse, parseIntakeResponse } from '../intake/intake'
import { parseBrowserJob } from '../browser/contracts'
import type { BrowserJob, BrowserControl } from './types'
import type {
  AudienceSnapshot, BriefDraftRequest, CreateProjectInput, BriefDraftResponse, CampaignRun, Conversation, ConversationFact, ConversationSummary, DraftRevision, Health, IdeaResearchPlan, IdeaResearchRun, IntakeMessage, IntakeRequest, IntakeResponse, Project,
  ProviderQuota, SearchProgress, SearchRun, SessionState, UploadReceipt, VideoRender, VideoRenderConfig, VideoSnapshot, VideoTemplate,
} from './types'
import { parseSessionState, SESSION_EXPIRED_EVENT } from '../sessions/contracts'

export { DomainError } from './errors'
export { COST } from '../integrations/costs'

const PROVENANCE = 'provider endpoint sourceUrl retrievedAt providerObservedAt snapshotId isCached isStale missingFields'
const VIDEO = `providerVideoId creatorId url caption publishedAt views likes comments shares provenance { ${PROVENANCE} }`
// The server stops each model call after 60 s; the rest covers the source lookup and the network.
const RELEASE_TIMEOUT_MS = 80_000
// Research writes up to three ideas, one model call of at most 60 s each, after reading the pages.
const RESEARCH_TIMEOUT_MS = 230_000
const REGROUP_TIMEOUT_MS = 200_000
const BRIEF = 'id version createdAt freeText genre keywords languages targetCountries targetRegion budgetMinor reserveBps startDate actions { creators plan budget video marketing }'
const SEARCH = `id query briefRevisionId briefVersion status createdAt creditsCharged partialErrors provenance { ${PROVENANCE} }
  matches { creatorId contentFitScore scoreVersion scoreBreakdown medianEr medianViews sampleSize sampleFrom sampleTo warnings audienceVerification evidenceIds inactive
    profile { providerId handle displayName bio profileUrl followerCount avatarUrl provenance { ${PROVENANCE} } }
    videos { ${VIDEO} } videoProvenance { ${PROVENANCE} } }
  references { ${VIDEO} }`
const AUDIENCE = `creatorId countries { countryCode share } measurementWindow coverage completeness verification provenance { ${PROVENANCE} }`
const CAMPAIGN = `id createdAt status model error result { briefRevisionId searchRunId strategy invitationBody invitationCreatorId evidenceIds assumptions generationMode generationError
    planItems { dayOffset date creatorId task scriptId evidenceIds } videoScripts { id hook shots caption evidenceIds } }`
const RESEARCH = 'id createdAt finishedAt briefRevisionId briefVersion queries days language status generationMode model error creditsCharged data'
const PROJECT = `id title artist sourceUrl uploadId filename duration tags createdAt
  brief { ${BRIEF} } briefs { ${BRIEF} }
  shortlist { creatorId handle rateMinor } searches { ${SEARCH} }
  audiences { ${AUDIENCE} }
  campaigns { ${CAMPAIGN} }
  drafts { id creatorId body createdAt }
  budget { currency budgetMinor reserveMinor knownCostsMinor remainingMinor unknownRates withinKnownBudget }
  videoTemplates { id createdAt briefRevisionId generationMode model error data }
  videoRenders { id templateId createdAt status config error filename uploadId audioDuration }
  ideaResearchRuns { ${RESEARCH} }`


export type Palette = VideoRenderConfig['palette']

/** Saved search videos ranked by views for a template base. Not yet in the published backend contract. */
export interface ReferenceOptions {
  videos: VideoSnapshot[]
  sampleSize: number
  rankedSampleSize: number
  rankingMetric: 'VIEWS'
  scope: 'SAVED_SEARCH_SAMPLE'
  searchRunId: string | null
}

/** Template base: a research idea, a saved search reference, or neither (own idea); never both. */
export interface TemplateSource {
  language: string
  searchRunId: string | null
  referenceVideoId: string | null
  researchRunId: string | null
  ideaId: string | null
}

/** Video template and render operations; the published backend contract does not offer them yet. */
export interface VideoStudioApi {
  videoReferenceOptions(projectId: string, searchRunId: string | null): Promise<ReferenceOptions>
  createVideoTemplate(projectId: string, source: TemplateSource): Promise<VideoTemplate>
  renderVideo(projectId: string, templateId: string, uploadId: string, texts: string[], startSeconds: number, palette: Palette): Promise<VideoRender>
}

/** Project operations used by release sections through the configured server. */
export interface ProjectApi {
  /** Null while the backend does not offer video templates and renders. */
  readonly video: VideoStudioApi | null
  project(id: string): Promise<Project>
  uploadAudio(file: File): Promise<UploadReceipt>
  searchCreators(projectId: string, query: string): Promise<SearchRun>
  searchProgress(projectId: string): Promise<SearchProgress | null>
  providerQuota(): Promise<ProviderQuota>
  refreshCreatorMetrics(projectId: string, searchRunId: string, creatorId: string): Promise<SearchRun>
  verifyAudience(projectId: string, creatorId: string, refresh: boolean): Promise<AudienceSnapshot>
  setShortlist(projectId: string, creatorIds: string[]): Promise<Project>
  setCreatorRate(projectId: string, creatorId: string, rateMinor: number | null): Promise<Project>
  generateCampaign(projectId: string, searchRunId: string): Promise<CampaignRun>
  saveOutreachDraft(projectId: string, creatorId: string, body: string): Promise<DraftRevision>
  /** With no queries the backend suggests them from the brief. */
  ideaResearchPlan(projectId: string, queries: string[], days: number): Promise<IdeaResearchPlan>
  runIdeaResearch(projectId: string, queries: string[], days: number): Promise<IdeaResearchRun>
  regroupIdeaResearch(projectId: string, researchRunId: string): Promise<IdeaResearchRun>
}

function object(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** Own the actual HTTP boundary, including cookies, CSRF rotation, and explicit failures. */
export class ApiClient implements ProjectApi {
  readonly video: VideoStudioApi | null = null

  constructor(private readonly baseUrl: string) {}

  /** Execute one bounded request without substituting a response after failure. */
  private async request<T>(path: string, method: string = 'GET', body?: object | FormData, timeoutMs: number = 15000, signal?: AbortSignal): Promise<T> {
    const headers: Record<string, string> = {}
    if (method !== 'GET') {
      const token = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]*)/)?.[1]
      if (!token) throw new DomainError('CSRF_REQUIRED', 'Establish a session before submitting changes.')
      headers['X-CSRFToken'] = decodeURIComponent(token)
    }
    if (body && !(body instanceof FormData)) headers['Content-Type'] = 'application/json'
    const response = await fetch(this.baseUrl + path, {
      method, credentials: 'same-origin', headers,
      body: body instanceof FormData ? body : body ? JSON.stringify(body) : undefined,
      signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(timeoutMs)]) : AbortSignal.timeout(timeoutMs),
    })
    if (response.status === 204) return undefined as T
    const text = await response.text()
    let payload: unknown
    try {
      payload = JSON.parse(text)
    } catch (error) {
      throw new DomainError(response.ok ? 'INVALID_RESPONSE' : 'API_UNAVAILABLE',
        response.ok ? 'The API returned a response that is not JSON.' : `The API is unavailable (HTTP ${response.status}).`,
        { cause: error })
    }
    if (!object(payload)) throw new DomainError('INVALID_RESPONSE', 'The API returned an invalid response.')
    if (!response.ok) {
      if (response.status === 401) window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT))
      throw new DomainError(typeof payload.code === 'string' ? payload.code : 'HTTP_ERROR',
        typeof payload.message === 'string' ? payload.message : `HTTP ${response.status}`)
    }
    return payload as T
  }

  /** Execute a supported GraphQL operation and surface domain failures. */
  private async graphql<T>(query: string, variables: Record<string, unknown> = {}, timeoutMs: number = 15000): Promise<T> {
    const result = await this.request<{ data?: T; errors?: { message: string; extensions?: { code?: string } }[] }>('/graphql/', 'POST', { query, variables }, timeoutMs)
    if (result.errors?.length) {
      if (result.errors[0].extensions?.code === 'AUTH_REQUIRED') window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT))
      throw new DomainError(result.errors[0].extensions?.code ?? 'GRAPHQL_ERROR', result.errors[0].message)
    }
    if (!result.data) throw new DomainError('INVALID_RESPONSE', 'The API returned no GraphQL data.')
    return result.data
  }

  /** Read the actual server session and obtain its CSRF cookie. */
  async session(): Promise<SessionState> {
    return parseSessionState(await this.request<unknown>('/session/'))
  }

  /** Terminate the server session with its current CSRF token. */
  async logout(): Promise<SessionState> {
    const state = parseSessionState(await this.request<unknown>('/session/', 'DELETE'))
    if (state.authenticated) throw new DomainError('INVALID_RESPONSE', 'The server did not end the session.')
    return state
  }

  /** Read database-backed service health. */
  health(): Promise<Health> { return this.request('/health/') }

  /** Admit one real, account-owned browser operation with a stable retry identity. */
  async startBrowser(target: string, key: string): Promise<BrowserJob> {
    await this.session()
    return parseBrowserJob(await this.request('/browser/', 'POST', { target, key }))
  }

  /** Restore authoritative state after reload or stream disconnection. */
  async browserJob(id: string): Promise<BrowserJob> {
    return parseBrowserJob(await this.request(`/browser/${encodeURIComponent(id)}/`))
  }

  /** Submit one CSRF-protected, epoch-checked browser command. */
  async controlBrowser(id: string, command: BrowserControl): Promise<BrowserJob> {
    return parseBrowserJob(await this.request(`/browser/${encodeURIComponent(id)}/`, 'POST', command))
  }

  /** Start a track brief from the link, or run its next step; each call makes at most one model request. */
  async draftBrief(input: BriefDraftRequest, signal: AbortSignal): Promise<BriefDraftResponse> {
    await this.session()
    return parseDraftResponse(await this.request<unknown>('/intake/draft/', 'POST', input, RELEASE_TIMEOUT_MS, signal))
  }

  /** Submit a user-initiated message in the current release, or a link that is not a track. */
  async analyzeIntake(input: IntakeRequest, signal: AbortSignal): Promise<IntakeResponse> {
    await this.session()
    return parseIntakeResponse(await this.request<unknown>('/intake/', 'POST', input, RELEASE_TIMEOUT_MS, signal))
  }

  /** List the account's stored conversations, newest activity first. */
  async conversations(): Promise<ConversationSummary[]> {
    return parseConversationList(await this.request<unknown>('/conversations/'))
  }

  /** Read one stored conversation with its messages and facts. */
  async conversation(id: string): Promise<Conversation> {
    return parseConversation(await this.request<unknown>(`/conversations/${encodeURIComponent(id)}/`))
  }

  /** Store a new conversation, keeping complete earlier turns from this browser. */
  async startConversation(messages: IntakeMessage[], sourceToken?: string): Promise<Conversation> {
    return parseConversation(await this.request<unknown>('/conversations/', 'POST', { messages, sourceToken }))
  }

  /** Answer the next message with the stored facts and recent turns as context. */
  async sendConversationMessage(id: string, content: string, signal: AbortSignal, revisionId?: string): Promise<Conversation> {
    return parseConversation(await this.request<unknown>(`/conversations/${encodeURIComponent(id)}/messages/`, 'POST', { content, revisionId }, RELEASE_TIMEOUT_MS, signal))
  }

  /** Keep exactly these facts; a fact left out is removed. */
  async updateConversationFacts(id: string, facts: Pick<ConversationFact, 'key' | 'value'>[]): Promise<Conversation> {
    return parseConversation(await this.request<unknown>(`/conversations/${encodeURIComponent(id)}/facts/`, 'PUT', { facts }))
  }

  /** Delete a stored conversation and its messages. */
  async deleteConversation(id: string): Promise<void> {
    await this.request<undefined>(`/conversations/${encodeURIComponent(id)}/`, 'DELETE')
  }

  /** Read the authenticated account's persisted project list. */
  async projects(): Promise<Project[]> {
    return (await this.graphql<{ projects: Project[] }>(`{ projects { ${PROJECT} } }`)).projects
  }

  /** Read one owned project from the database. */
  async project(id: string): Promise<Project> {
    return (await this.graphql<{ project: Project }>(`query($id:ID!){project(id:$id){${PROJECT}}}`, { id })).project
  }

  /** Create an owned project from exactly one source: a link or an uploaded audio file. */
  async createProject(input: CreateProjectInput): Promise<Project> {
    return (await this.graphql<{ createProject: Project }>(`mutation($input:CreateProjectInput!){createProject(input:$input){${PROJECT}}}`, { input })).createProject
  }

  /** Upload actual audio bytes for server-side validation and persistent storage. */
  uploadAudio(file: File): Promise<UploadReceipt> {
    const form = new FormData()
    form.set('file', file)
    return this.request('/uploads/', 'POST', form, 120000)
  }

  /** Read the project's creator search in progress, or null when none runs. Free. */
  async searchProgress(projectId: string): Promise<SearchProgress | null> {
    return (await this.graphql<{ creatorSearchProgress: SearchProgress | null }>(`query($id:ID!){creatorSearchProgress(projectId:$id){searchRunId query startedAt stage candidates profiles enriched creditsCharged}}`, { id: projectId })).creatorSearchProgress
  }

  /** Read provider credits from the server ledger. Free; makes no provider call. */
  async providerQuota(): Promise<ProviderQuota> {
    return (await this.graphql<{ providerQuota: ProviderQuota }>('{providerQuota{creditsCharged creditsCommitted creditsRemaining spendLimit creditReserve availableToSpend unresolvedCalls}}')).providerQuota
  }

  /** Search creators for the latest brief; spends provider credits. */
  async searchCreators(projectId: string, query: string): Promise<SearchRun> {
    return (await this.graphql<{ searchCreators: SearchRun }>(`mutation($id:ID!,$q:String!){searchCreators(projectId:$id,query:$q){${SEARCH}}}`, { id: projectId, q: query }, 120000)).searchCreators
  }

  /** Refetch one candidate's profile and videos into a new run. */
  async refreshCreatorMetrics(projectId: string, searchRunId: string, creatorId: string): Promise<SearchRun> {
    return (await this.graphql<{ refreshCreatorMetrics: SearchRun }>(`mutation($id:ID!,$run:ID!,$c:ID!){refreshCreatorMetrics(projectId:$id,searchRunId:$run,creatorId:$c){${SEARCH}}}`, { id: projectId, run: searchRunId, c: creatorId }, 120000)).refreshCreatorMetrics
  }

  /** Return the saved audience report, or fetch a new one when refresh is set. */
  async verifyAudience(projectId: string, creatorId: string, refresh: boolean): Promise<AudienceSnapshot> {
    return (await this.graphql<{ verifyAudience: AudienceSnapshot }>(`mutation($id:ID!,$c:ID!,$r:Boolean!){verifyAudience(projectId:$id,creatorId:$c,refresh:$r){${AUDIENCE}}}`, { id: projectId, c: creatorId, r: refresh }, 120000)).verifyAudience
  }

  /** Replace the shortlist with up to three creators from saved results. */
  async setShortlist(projectId: string, creatorIds: string[]): Promise<Project> {
    return (await this.graphql<{ setShortlist: Project }>(`mutation($id:ID!,$ids:[ID!]!){setShortlist(projectId:$id,creatorIds:$ids){${PROJECT}}}`, { id: projectId, ids: creatorIds })).setShortlist
  }

  /** Set or clear one shortlisted creator's rate in EUR cents. */
  async setCreatorRate(projectId: string, creatorId: string, rateMinor: number | null): Promise<Project> {
    return (await this.graphql<{ setCreatorRate: Project }>(`mutation($id:ID!,$c:ID!,$rate:Int){setCreatorRate(projectId:$id,creatorId:$c,rateMinor:$rate){${PROJECT}}}`, { id: projectId, c: creatorId, rate: rateMinor })).setCreatorRate
  }

  /** Generate a new campaign version from a search of the current brief. */
  async generateCampaign(projectId: string, searchRunId: string): Promise<CampaignRun> {
    return (await this.graphql<{ generateCampaign: CampaignRun }>(`mutation($id:ID!,$run:ID!){generateCampaign(projectId:$id,searchRunId:$run){${CAMPAIGN}}}`, { id: projectId, run: searchRunId }, 90000)).generateCampaign
  }

  /** Save a new invitation revision for one creator; nothing is sent. */
  async saveOutreachDraft(projectId: string, creatorId: string, body: string): Promise<DraftRevision> {
    return (await this.graphql<{ saveOutreachDraft: DraftRevision }>(`mutation($id:ID!,$c:ID!,$body:String!){saveOutreachDraft(projectId:$id,creatorId:$c,body:$body){id creatorId body createdAt}}`, { id: projectId, c: creatorId, body })).saveOutreachDraft
  }

  /** Estimate research cost; with no queries, suggest them from the brief. */
  async ideaResearchPlan(projectId: string, queries: string[], days: number): Promise<IdeaResearchPlan> {
    return (await this.graphql<{ ideaResearchPlan: IdeaResearchPlan }>(`query($id:ID!,$q:[String!]!,$d:Int!){ideaResearchPlan(projectId:$id,queries:$q,days:$d){queries maxQueries estimatedCredits maxVideos availableToSpend}}`, { id: projectId, q: queries, d: days })).ideaResearchPlan
  }

  /** Research ideas for the latest brief; spends one credit per query. */
  async runIdeaResearch(projectId: string, queries: string[], days: number): Promise<IdeaResearchRun> {
    return (await this.graphql<{ runIdeaResearch: IdeaResearchRun }>(`mutation($id:ID!,$q:[String!]!,$d:Int!){runIdeaResearch(projectId:$id,queries:$q,days:$d){${RESEARCH}}}`, { id: projectId, q: queries, d: days }, RESEARCH_TIMEOUT_MS)).runIdeaResearch
  }

  /** Regroup a saved run's videos into new ideas without provider calls. */
  async regroupIdeaResearch(projectId: string, researchRunId: string): Promise<IdeaResearchRun> {
    return (await this.graphql<{ regroupIdeaResearch: IdeaResearchRun }>(`mutation($id:ID!,$run:ID!){regroupIdeaResearch(projectId:$id,researchRunId:$run){${RESEARCH}}}`, { id: projectId, run: researchRunId }, REGROUP_TIMEOUT_MS)).regroupIdeaResearch
  }
}

let client: ApiClient | undefined

/** Construct the browser's API dependency once at its first application use. */
export function getApiClient(): ApiClient {
  return client ??= new ApiClient('/api')
}
