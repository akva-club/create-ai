import type { PlanOptions, PostEditInput } from './types'
import { AiActivity } from './AiActivity'
import { DomainError } from './errors'
import { parseConversation, parseConversationList, parseDraftResponse, parseIntakeResponse } from '../intake/intake'
import { parseBrowserJob } from '../browser/contracts'
import type { BrowserJob, BrowserControl, MarketingWorkspace, MarketingAction } from './types'
import type {
  AudienceSnapshot, BudgetAdvice, BudgetEditInput, CreatorFiltersInput, BriefDraftRequest, BriefSection, CreateProjectInput, BriefDraftResponse, CampaignRun, Conversation, ConversationFact, ConversationSummary, DraftRevision, Health, IdeaResearchPlan, IdeaResearchRun, IntakeMessage, IntakeRequest, IntakeResponse, Project,
  ProviderQuota, ReferenceOptions, SearchProgress, SearchRun, SessionState, TemplateSourceInput as TemplateSource, UploadReceipt, VideoJob, VideoRender, VideoRenderConfig, VideoTemplate,
} from './types'
import { parseSessionState, SESSION_EXPIRED_EVENT } from '../sessions/contracts'
import { localDate } from '../common/format'

export { DomainError } from './errors'
export { COST } from '../integrations/costs'

const PROVENANCE = 'provider endpoint sourceUrl retrievedAt providerObservedAt snapshotId isCached isStale missingFields'
const VIDEO = `providerVideoId creatorId url coverUrl caption publishedAt views likes comments shares provenance { ${PROVENANCE} }`
// The server stops each model call after 60 s; the rest covers the source lookup and the network.
const RELEASE_TIMEOUT_MS = 80_000
// Research writes up to three ideas, one model call of at most 60 s each, after reading the pages.
const RESEARCH_TIMEOUT_MS = 230_000
const REGROUP_TIMEOUT_MS = 200_000
// A template is one model call of at most 90 s; a card render stops after 150 s.
const TEMPLATE_TIMEOUT_MS = 120_000
const RENDER_TIMEOUT_MS = 180_000
const BRIEF = `id version promotion createdAt freeText genre keywords languages targetCountries targetRegion budgetMinor reserveBps startDate
  actions { creators plan budget video marketing }
  estimate { postsPerMarket postCapMinor productionMinor promotionMinor rationale }`
const SEARCH = `id query briefRevisionId briefVersion status createdAt creditsCharged partialErrors provenance { ${PROVENANCE} }
  discovery { videoCount creatorCount skippedCount pageCount } excluded { handle reasons }
  matches { creatorId sourceVideoId matchedDirections contentFitScore scoreVersion scoreBreakdown medianEr medianViews sampleSize sampleFrom sampleTo warnings audienceVerification evidenceIds inactive
    profile { providerId handle displayName bio profileUrl followerCount followingCount likeCount verified avatarUrl provenance { ${PROVENANCE} } }
    videos { ${VIDEO} } videoProvenance { ${PROVENANCE} } }
  references { ${VIDEO} }`
const AUDIENCE = `creatorId countries { countryCode share } measurementWindow coverage completeness verification provenance { ${PROVENANCE} }`
const CAMPAIGN = `id createdAt status model error result { briefRevisionId searchRunId strategy invitationBody invitationCreatorId evidenceIds assumptions generationMode generationError
    revision targetPosts marketingUsed
    options { goal stage format days postsPerWeek minutesPerPost resources researchRunId collaborations startDate }
    learning { direction task hook metric sampleSize ageHours }
    planItems { dayOffset date creatorId task scriptId evidenceIds direction researchIdeaId metric status locked videoUrl
      observation { observedAt publishedAt views likes comments shares } }
    videoScripts { id hook alternateHook shots caption cta hypothesis evidenceIds } }`
const TEMPLATE = 'id createdAt briefRevisionId generationMode model error data'
const RENDER = 'id templateId createdAt status config error filename uploadId audioDuration fileUrl'
const JOB = 'id createdAt kind templateId scene prompt status error model finishedAt fileUrl uploadId filename audioDuration startSeconds lyrics { start end text }'
const RESEARCH = 'id createdAt finishedAt briefRevisionId briefVersion queries days language status generationMode model error creditsCharged data'
const PROJECT = `id title artist sourceUrl uploadId filename duration tags createdAt
  brief { ${BRIEF} } briefs { ${BRIEF} }
  shortlist { creatorId handle rateMinor included posts quoteMinor paymentStatus deadline } searches { ${SEARCH} }
  audiences { ${AUDIENCE} }
  campaigns { ${CAMPAIGN} }
  drafts { id creatorId body createdAt }
  budget { version currency budgetMinor reserveMinor knownCostsMinor remainingMinor unknownRates withinKnownBudget
    plan { creators ads production promo adCpmMinor soundBps streamBps expenses { category title amountMinor status day } } }
  videoTemplates { ${TEMPLATE} }
  videoRenders { ${RENDER} }
  videoJobs { ${JOB} }
  ideaResearchRuns { ${RESEARCH} }`


export type CampaignAction =
  | { operation: 'continueCampaign' }
  | { operation: 'saveCampaignPost'; scriptId: string; edit: PostEditInput }
  | { operation: 'refreshCampaignPost' | 'regenerateCampaignPost'; scriptId: string }

export type Palette = VideoRenderConfig['palette']

export type { ReferenceOptions, TemplateSourceInput as TemplateSource } from './types'

/** Video template and card render operations. */
export interface VideoStudioApi {
  videoReferenceOptions(projectId: string, searchRunId: string | null): Promise<ReferenceOptions>
  createVideoTemplate(projectId: string, source: TemplateSource): Promise<VideoTemplate>
  renderVideo(projectId: string, templateId: string, uploadId: string, texts: string[], startSeconds: number, palette: Palette): Promise<VideoRender>
  /** Save the edited video prompts and queue clips of the chosen scenes for the video PC. */
  generateSceneClips(projectId: string, templateId: string, prompts: string[], scenes: number[]): Promise<VideoJob[]>
  /** Put the lyrics sung from `startSeconds` on the scenes and queue clips that show them. */
  matchClipsToLyrics(projectId: string, templateId: string, uploadId: string, startSeconds: number): Promise<VideoJob[]>
  /** Queue a download of the song from the project link for the video PC. */
  fetchSoundtrack(projectId: string): Promise<VideoJob>
}

/** Project operations used by release sections through the configured server. */
export interface ProjectApi {
  readonly video: VideoStudioApi
  project(id: string): Promise<Project>
  uploadAudio(file: File): Promise<UploadReceipt>
  suggestCreatorDirections(projectId: string, seed: string): Promise<string[]>
  searchCreators(projectId: string, query: string, filters: CreatorFiltersInput): Promise<SearchRun>
  searchProgress(projectId: string): Promise<SearchProgress | null>
  providerQuota(): Promise<ProviderQuota>
  refreshCreatorMetrics(projectId: string, searchRunId: string, creatorId: string): Promise<SearchRun>
  verifyAudience(projectId: string, creatorId: string, refresh: boolean): Promise<AudienceSnapshot>
  setShortlist(projectId: string, creatorIds: string[]): Promise<Project>
  applyBudget(projectId: string, input: BudgetEditInput): Promise<Project>
  recommendBudget(projectId: string, version: string): Promise<BudgetAdvice>
  generateCampaign(projectId: string, searchRunId: string | null, options: PlanOptions): Promise<CampaignRun>
  updateCampaign(projectId: string, run: CampaignRun, action: CampaignAction): Promise<CampaignRun>
  saveOutreachDraft(projectId: string, creatorId: string, body: string): Promise<DraftRevision>
  /** Read keyword suggestions for this brief independently of the provider balance. */
  suggestVideoQueries(projectId: string): Promise<string[]>
  runIdeaResearch(projectId: string, queries: string[], days: number): Promise<IdeaResearchRun>
  regroupIdeaResearch(projectId: string, researchRunId: string): Promise<IdeaResearchRun>
}

function object(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** Own the actual HTTP boundary, including cookies, CSRF rotation, and explicit failures. */
export class ApiClient implements ProjectApi {
  readonly ai = new AiActivity()
  readonly video: VideoStudioApi = {
    videoReferenceOptions: async (projectId, searchRunId) =>
      (await this.graphql<{ videoReferenceOptions: ReferenceOptions }>(`query($id:ID!,$search:ID){videoReferenceOptions(projectId:$id,searchRunId:$search){videos { ${VIDEO} } sampleSize rankedSampleSize rankingMetric scope searchRunId}}`, { id: projectId, search: searchRunId })).videoReferenceOptions,
    createVideoTemplate: async (projectId, source) =>
      (await this.ai.track(this.graphql<{ createVideoTemplate: VideoTemplate }>(`mutation($id:ID!,$source:TemplateSourceInput!){createVideoTemplate(projectId:$id,source:$source){${TEMPLATE}}}`, { id: projectId, source }, TEMPLATE_TIMEOUT_MS))).createVideoTemplate,
    renderVideo: async (projectId, templateId, uploadId, texts, startSeconds, palette) =>
      (await this.graphql<{ renderVideo: VideoRender }>(`mutation($id:ID!,$template:ID!,$upload:ID!,$texts:[String!]!,$start:Float!,$palette:String!){renderVideo(projectId:$id,templateId:$template,uploadId:$upload,texts:$texts,startSeconds:$start,palette:$palette){${RENDER}}}`, { id: projectId, template: templateId, upload: uploadId, texts, start: startSeconds, palette }, RENDER_TIMEOUT_MS)).renderVideo,
    generateSceneClips: async (projectId, templateId, prompts, scenes) =>
      (await this.ai.track(this.graphql<{ generateSceneClips: VideoJob[] }>(`mutation($id:ID!,$template:ID!,$prompts:[String!]!,$scenes:[Int!]!){generateSceneClips(projectId:$id,templateId:$template,prompts:$prompts,scenes:$scenes){${JOB}}}`, { id: projectId, template: templateId, prompts, scenes }))).generateSceneClips,
    matchClipsToLyrics: async (projectId, templateId, uploadId, startSeconds) =>
      (await this.ai.track(this.graphql<{ matchClipsToLyrics: VideoJob[] }>(`mutation($id:ID!,$template:ID!,$upload:ID!,$start:Float!){matchClipsToLyrics(projectId:$id,templateId:$template,uploadId:$upload,startSeconds:$start){${JOB}}}`, { id: projectId, template: templateId, upload: uploadId, start: startSeconds }, TEMPLATE_TIMEOUT_MS))).matchClipsToLyrics,
    fetchSoundtrack: async (projectId) =>
      (await this.graphql<{ fetchSoundtrack: VideoJob }>(`mutation($id:ID!){fetchSoundtrack(projectId:$id){${JOB}}}`, { id: projectId })).fetchSoundtrack,
  }

  constructor(private readonly baseUrl: string) {}

  /** Execute one bounded request without substituting a response after failure. */
  private async request<T>(path: string, method: string = 'GET', body?: object | FormData, timeoutMs: number = 15000, signal?: AbortSignal): Promise<T> {
    // Dates such as "today" and "next Friday" follow the user's calendar, not the server's.
    const headers: Record<string, string> = { 'X-Client-Date': localDate(new Date()) }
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

  /** Read or update the current marketing workspace only while the release section is open. */
  async marketing(projectId: string, briefId: string, action?: MarketingAction, signal?: AbortSignal): Promise<MarketingWorkspace> {
    const path = `/marketing/${encodeURIComponent(projectId)}/${encodeURIComponent(briefId)}/`
    const external = action?.action === 'generate' || action?.action === 'trends'
    const request = this.request<MarketingWorkspace>(path, action ? 'POST' : 'GET', action, external ? RELEASE_TIMEOUT_MS : 15000, signal)
    const state = await (action?.action === 'generate' ? this.ai.track(request) : request)
    if (state.briefId !== briefId || !Array.isArray(state.searches) || !Array.isArray(state.results)
      || !Array.isArray(state.opportunities) || !Array.isArray(state.links)
      || typeof state.trendWarning !== 'boolean' || (state.plan && typeof state.plan.canUpdateFromTrends !== 'boolean')
      || !Array.isArray(state.trends) || state.trends.some(row => !Array.isArray(row.videos)
        || row.videos.some(video => typeof video.caption !== 'string' || !/^https:\/\/www\.tiktok\.com\/@[\w.]*\/video\/\d+$/.test(video.url)
          || typeof video.providerVideoId !== 'string' || video.url.split('/').pop() !== video.providerVideoId
          || (video.coverUrl != null && (typeof video.coverUrl !== 'string' || !video.coverUrl.startsWith('https://')))
          || [video.likes, video.views].some(count => count !== null && !/^\d+$/.test(count))))
      || state.searches.some(row => typeof row.requestKey !== 'string' || !Array.isArray(row.captureIds)
        || row.captureIds.some(id => !state.opportunities.some(item => item.captureId === id)))
      || state.opportunities.some(item => !/^https:\/\//i.test(item.url))
      || state.links.some(item => !/^\/api\/marketing\/listen\/[a-f0-9-]+\/$/.test(item.path))) {
      throw new DomainError('INVALID_RESPONSE', 'Invalid marketing workspace.')
    }
    return state
  }

  /** Poll only a job status until the original pages are ready to score. */
  async marketingProgress(projectId: string, briefId: string, jobId: string, signal: AbortSignal): Promise<string> {
    const path = `/marketing/${encodeURIComponent(projectId)}/${encodeURIComponent(briefId)}/?watch=${encodeURIComponent(jobId)}`
    const state = await this.request<{ status: string }>(path, 'GET', undefined, 15000, signal)
    if (typeof state.status !== 'string') throw new DomainError('INVALID_RESPONSE', 'Invalid research progress.')
    return state.status
  }

  /** Restore authoritative state after reload or stream disconnection. */
  async browserJob(id: string): Promise<BrowserJob> {
    return parseBrowserJob(await this.request(`/browser/${encodeURIComponent(id)}/`))
  }

  /** Submit one CSRF-protected, epoch-checked browser command. */
  async controlBrowser(id: string, command: BrowserControl): Promise<BrowserJob> {
    return parseBrowserJob(await this.request(`/browser/${encodeURIComponent(id)}/`, 'POST', command))
  }

  /** Start a campaign brief from the link, or run its next step; each call makes at most one model request. */
  async draftBrief(input: BriefDraftRequest, signal: AbortSignal): Promise<BriefDraftResponse> {
    if ('messages' in input) await this.session()
    return parseDraftResponse(await this.ai.track(this.request<unknown>('/intake/draft/', 'POST', input, RELEASE_TIMEOUT_MS, signal)))
  }

  /** Submit a user-initiated message in the current release, or a link that is not a track. */
  async analyzeIntake(input: IntakeRequest, signal: AbortSignal): Promise<IntakeResponse> {
    await this.session()
    return parseIntakeResponse(await this.ai.track(this.request<unknown>('/intake/', 'POST', input, RELEASE_TIMEOUT_MS, signal)))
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
  async sendConversationMessage(id: string, content: string, signal: AbortSignal, revisionId?: string, section?: BriefSection, allowPaidSources = false): Promise<Conversation> {
    return parseConversation(await this.ai.track(this.request<unknown>(`/conversations/${encodeURIComponent(id)}/messages/`, 'POST', { content, revisionId, section, allowPaidSources }, RELEASE_TIMEOUT_MS, signal)))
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

  /** Ask for editable video topics separately from a paid TikTok search. */
  async suggestCreatorDirections(projectId: string, seed: string): Promise<string[]> {
    return (await this.ai.track(this.graphql<{ suggestCreatorDirections: string[] }>(
      'mutation($id:ID!,$seed:String!){suggestCreatorDirections(projectId:$id,seed:$seed)}',
      { id: projectId, seed }, RELEASE_TIMEOUT_MS,
    ))).suggestCreatorDirections
  }

  /** Search creators for the latest brief within the selected credit ceiling. */
  async searchCreators(projectId: string, query: string, filters: CreatorFiltersInput): Promise<SearchRun> {
    return (await this.graphql<{ searchCreators: SearchRun }>(`mutation($id:ID!,$q:String!,$filters:CreatorFiltersInput!){searchCreators(projectId:$id,query:$q,filters:$filters){${SEARCH}}}`, { id: projectId, q: query, filters }, 120000)).searchCreators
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

  /** Apply selected packages and expenses atomically to the saved release. */
  async applyBudget(projectId: string, input: BudgetEditInput): Promise<Project> {
    return (await this.graphql<{ applyBudget: Project }>(
      `mutation($id:ID!,$input:BudgetEditInput!){applyBudget(projectId:$id,input:$input){${PROJECT}}}`,
      { id: projectId, input },
    )).applyBudget
  }

  /** Ask the configured model for a suggestion only after an explicit request. */
  async recommendBudget(projectId: string, version: string): Promise<BudgetAdvice> {
    return (await this.ai.track(this.graphql<{ recommendBudget: BudgetAdvice }>(
      'mutation($id:ID!,$version:String!){recommendBudget(projectId:$id,version:$version){strategy reason nextStep}}',
      { id: projectId, version }, RELEASE_TIMEOUT_MS,
    ))).recommendBudget
  }

  /** Start a plan with the selected sources and production constraints. */
  async generateCampaign(projectId: string, searchRunId: string | null, options: PlanOptions): Promise<CampaignRun> {
    return (await this.ai.track(this.graphql<{ generateCampaign: CampaignRun }>(
      `mutation($projectId:ID!,$searchRunId:ID,$options:PlanOptionsInput!){
        generateCampaign(projectId:$projectId,searchRunId:$searchRunId,options:$options){${CAMPAIGN}}}`,
      { projectId, searchRunId, options }, 90000))).generateCampaign
  }

  /** Send an explicit versioned edit, model batch or paid refresh. */
  async updateCampaign(projectId: string, run: CampaignRun, action: CampaignAction): Promise<CampaignRun> {
    const { operation, ...params } = action
    const script = 'scriptId' in action
    const edit = 'edit' in action
    const request = this.graphql<{ updated: CampaignRun }>(
      `mutation($projectId:ID!,$runId:ID!,$revision:Int!${script ? ',$scriptId:String!' : ''}${edit ? ',$edit:PostEditInput!' : ''}){
        updated:${operation}(projectId:$projectId,runId:$runId,revision:$revision${script ? ',scriptId:$scriptId' : ''}${edit ? ',edit:$edit' : ''}){${CAMPAIGN}}}`,
      { projectId, runId: run.id, revision: run.result?.revision, ...params }, 90000)
    const writing = operation === 'continueCampaign' || operation === 'regenerateCampaignPost'
    return (await (writing ? this.ai.track(request) : request)).updated
  }

  /** Save a new invitation revision for one creator; nothing is sent. */
  async saveOutreachDraft(projectId: string, creatorId: string, body: string): Promise<DraftRevision> {
    return (await this.graphql<{ saveOutreachDraft: DraftRevision }>(`mutation($id:ID!,$c:ID!,$body:String!){saveOutreachDraft(projectId:$id,creatorId:$c,body:$body){id creatorId body createdAt}}`, { id: projectId, c: creatorId, body })).saveOutreachDraft
  }

  /** Request only the suggestions derived from the latest brief. */
  async suggestVideoQueries(projectId: string): Promise<string[]> {
    const data = await this.graphql<{ ideaResearchPlan: Pick<IdeaResearchPlan, 'queries'> }>(
      'query($id:ID!){ideaResearchPlan(projectId:$id,queries:[],days:7){queries}}', { id: projectId },
    )
    return data.ideaResearchPlan.queries
  }

  /** Research ideas for the latest brief; spends one credit per query. */
  async runIdeaResearch(projectId: string, queries: string[], days: number): Promise<IdeaResearchRun> {
    return (await this.ai.track(this.graphql<{ runIdeaResearch: IdeaResearchRun }>(`mutation($id:ID!,$q:[String!]!,$d:Int!){runIdeaResearch(projectId:$id,queries:$q,days:$d){${RESEARCH}}}`, { id: projectId, q: queries, d: days }, RESEARCH_TIMEOUT_MS))).runIdeaResearch
  }

  /** Regroup a saved run's videos into new ideas without provider calls. */
  async regroupIdeaResearch(projectId: string, researchRunId: string): Promise<IdeaResearchRun> {
    return (await this.ai.track(this.graphql<{ regroupIdeaResearch: IdeaResearchRun }>(`mutation($id:ID!,$run:ID!){regroupIdeaResearch(projectId:$id,researchRunId:$run){${RESEARCH}}}`, { id: projectId, run: researchRunId }, REGROUP_TIMEOUT_MS))).regroupIdeaResearch
  }
}

let client: ApiClient | undefined

/** Construct the browser's API dependency once at its first application use. */
export function getApiClient(): ApiClient {
  return client ??= new ApiClient('/api')
}
