import { DomainError } from './errors'
import { parseIntakeResponse } from '../lib/intake'
import type { BriefInput, BriefRevision, CreateProjectInput, Health, Project, SessionState, UploadReceipt, IntakeMessage, IntakeResponse } from './types'
import { parseSessionState, SESSION_EXPIRED_EVENT } from '../sessions/contracts'

export { DomainError } from './errors'

const PROVENANCE = 'provider endpoint sourceUrl retrievedAt providerObservedAt snapshotId isCached isStale missingFields'
const VIDEO = `providerVideoId creatorId url caption publishedAt views likes comments shares provenance { ${PROVENANCE} }`
const BRIEF = 'id version createdAt freeText genre keywords languages targetCountries targetRegion budgetMinor reserveBps startDate'
const SEARCH = `id query briefRevisionId briefVersion status createdAt creditsCharged partialErrors provenance { ${PROVENANCE} }
  matches { creatorId contentFitScore scoreVersion scoreBreakdown medianEr medianViews sampleSize sampleFrom sampleTo warnings audienceVerification evidenceIds
    profile { providerId handle displayName bio profileUrl followerCount provenance { ${PROVENANCE} } }
    videos { ${VIDEO} } videoProvenance { ${PROVENANCE} } }
  references { ${VIDEO} }`
const PROJECT = `id title artist sourceUrl uploadId filename duration tags createdAt
  brief { ${BRIEF} } briefs { ${BRIEF} }
  shortlist { creatorId handle rateMinor } searches { ${SEARCH} }
  audiences { creatorId countries { countryCode share } measurementWindow coverage completeness verification provenance { ${PROVENANCE} } }
  campaigns { id createdAt status model error result { briefRevisionId searchRunId strategy invitationBody invitationCreatorId evidenceIds assumptions generationMode generationError
    planItems { dayOffset date creatorId task scriptId evidenceIds } videoScripts { id hook shots caption evidenceIds } } }
  drafts { id creatorId body createdAt }
  budget { currency budgetMinor reserveMinor knownCostsMinor remainingMinor unknownRates withinKnownBudget }
  videoTemplates { id createdAt briefRevisionId generationMode model error data }
  videoRenders { id templateId createdAt status config error filename uploadId audioDuration }
  ideaResearchRuns { id createdAt finishedAt briefRevisionId briefVersion queries days language status generationMode model error creditsCharged data }`

function object(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** Own the actual HTTP boundary, including cookies, CSRF rotation, and explicit failures. */
export class ApiClient {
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
    const payload: unknown = await response.json()
    if (!object(payload)) throw new DomainError('INVALID_RESPONSE', 'The API returned an invalid response.')
    if (!response.ok) {
      if (response.status === 401) window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT))
      throw new DomainError(typeof payload.code === 'string' ? payload.code : 'HTTP_ERROR',
        typeof payload.message === 'string' ? payload.message : `HTTP ${response.status}`)
    }
    return payload as T
  }

  /** Execute a supported GraphQL operation and surface domain failures. */
  private async graphql<T>(query: string, variables: Record<string, unknown> = {}): Promise<T> {
    const result = await this.request<{ data?: T; errors?: { message: string; extensions?: { code?: string } }[] }>('/graphql/', 'POST', { query, variables })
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

  /** Inspect explicit sources and analyze a task through the configured backend model. */
  async analyzeIntake(messages: IntakeMessage[], signal: AbortSignal): Promise<IntakeResponse> {
    await this.session()
    return parseIntakeResponse(await this.request<unknown>('/intake/', 'POST', { messages }, 90000, signal))
  }

  /** Read the authenticated account's persisted project list. */
  async projects(): Promise<Project[]> {
    return (await this.graphql<{ projects: Project[] }>(`{ projects { ${PROJECT} } }`)).projects
  }

  /** Read one owned project from the database. */
  async project(id: string): Promise<Project> {
    return (await this.graphql<{ project: Project }>(`query($id:ID!){project(id:$id){${PROJECT}}}`, { id })).project
  }

  /** Persist a project using exactly one confirmed source. */
  async createProject(input: CreateProjectInput): Promise<Project> {
    return (await this.graphql<{ createProject: Project }>(`mutation($input:CreateProjectInput!){createProject(input:$input){${PROJECT}}}`, { input })).createProject
  }

  /** Append a real brief revision to an owned project. */
  async saveBrief(projectId: string, input: BriefInput): Promise<BriefRevision> {
    return (await this.graphql<{ saveBrief: BriefRevision }>(`mutation($id:ID!,$input:BriefInput!){saveBrief(projectId:$id,input:$input){${BRIEF}}}`, { id: projectId, input })).saveBrief
  }

  /** Upload actual audio bytes for server-side validation and persistent storage. */
  uploadAudio(file: File): Promise<UploadReceipt> {
    const form = new FormData()
    form.set('file', file)
    return this.request('/uploads/', 'POST', form, 120000)
  }
}

let client: ApiClient | undefined

/** Construct the browser's API dependency once at its first application use. */
export function getApiClient(): ApiClient {
  return client ??= new ApiClient('/api')
}
