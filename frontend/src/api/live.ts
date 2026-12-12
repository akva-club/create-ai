import type { Api } from './client'
import { DomainError } from './errors'
import type { Health, Project } from './types'

// Cookie обертається після login: читаємо csrftoken перед кожною mutation/upload/logout.
const csrf = () => decodeURIComponent(document.cookie.match(/(?:^|;\s*)csrftoken=([^;]*)/)?.[1] ?? '')

async function gql<T>(query: string, variables: Record<string, unknown> = {}): Promise<T> {
  const res = await fetch('/api/graphql/', {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf() },
    body: JSON.stringify({ query, variables }),
  })
  const body = await res.json().catch(() => null)
  // GraphQL errors перевіряємо навіть при HTTP 200.
  const err = body?.errors?.[0]
  if (err) throw new DomainError(err.extensions?.code ?? 'GRAPHQL_ERROR', err.message)
  if (!res.ok || !body?.data) throw new DomainError(body?.code ?? 'UPSTREAM_UNAVAILABLE', body?.message ?? `HTTP ${res.status}`)
  return body.data as T
}

const PROV = 'provider endpoint sourceUrl retrievedAt providerObservedAt snapshotId isCached isStale missingFields'
const VIDEO = `providerVideoId creatorId url caption publishedAt views likes comments shares provenance { ${PROV} }`
const BRIEF = 'id version createdAt freeText genre keywords languages targetCountries targetRegion budgetMinor reserveBps startDate'
const SEARCH = `id query briefRevisionId briefVersion status createdAt creditsCharged partialErrors provenance { ${PROV} }
  matches { creatorId contentFitScore scoreVersion scoreBreakdown medianEr medianViews sampleSize sampleFrom sampleTo warnings audienceVerification evidenceIds
    profile { providerId handle displayName bio profileUrl followerCount provenance { ${PROV} } }
    videos { ${VIDEO} } videoProvenance { ${PROV} } }
  references { ${VIDEO} }`
const PROJECT = `id title artist sourceUrl uploadId filename duration tags createdAt
  brief { ${BRIEF} } briefs { ${BRIEF} }
  shortlist { creatorId handle rateMinor }
  searches { ${SEARCH} }
  audiences { creatorId countries { countryCode share } measurementWindow coverage completeness verification provenance { ${PROV} } }
  campaigns { id createdAt status model error result { briefRevisionId searchRunId strategy invitationBody invitationCreatorId evidenceIds assumptions generationMode generationError
    planItems { dayOffset date creatorId task scriptId evidenceIds } videoScripts { id hook shots caption evidenceIds } } }
  drafts { id creatorId body createdAt }
  budget { currency budgetMinor reserveMinor knownCostsMinor remainingMinor unknownRates withinKnownBudget }
  videoTemplates { id createdAt briefRevisionId generationMode model error data }
  videoRenders { id templateId createdAt status config error fileUrl filename uploadId audioDuration }
  ideaResearchRuns { id createdAt finishedAt briefRevisionId briefVersion queries days language status generationMode model error creditsCharged data }`

export const liveApi: Api = {
  mode: 'live',
  projects: () => gql<{ projects: Project[] }>(`query { projects { ${PROJECT} } }`).then((d) => d.projects),
  project: (id) => gql<{ project: Project }>(`query($id: ID!) { project(id: $id) { ${PROJECT} } }`, { id }).then((d) => d.project),
  quota: async () => {
    const res = await fetch('/api/health/', { credentials: 'same-origin' })
    const h = (await res.json().catch(() => null)) as Health | null
    return h?.quota ?? null
  },
}
