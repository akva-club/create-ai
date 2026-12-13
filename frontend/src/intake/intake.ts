import { DomainError } from '../api/errors.ts'
import type {
  BriefDraft, BriefDraftResponse, Conversation, ConversationFact, ConversationSummary, IntakeMessage, IntakeResponse, Promotion, ReleaseBrief, SourceObservation,
} from '../api/types.ts'
import { isPromotion } from '../briefs/promotion.ts'

/** Accept only object records at the transport and storage boundaries. */
function object(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** Require public web URL syntax before displaying source links or images. */
function webUrl(value: unknown): boolean {
  if (typeof value !== 'string') return false
  try {
    const url = new URL(value)
    return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password
  } catch {
    return false
  }
}

/** Require nonblank copy and bounded identities without coercing vendor values. */
function text(value: unknown, limit: number): value is string {
  return typeof value === 'string' && !!value.trim() && value.length <= limit
}

/** Validate bounded model assumptions before presenting a cost breakdown. */
function validEstimate(value: unknown): boolean {
  if (value == null) return true
  return object(value) && text(value.rationale, 1200) && value.rationale.length >= 12 &&
    ['postsPerMarket', 'postCapMinor', 'productionMinor', 'promotionMinor'].every((field) => {
      const n = value[field]
      return typeof n === 'number' && Number.isSafeInteger(n) && n >= 0 && n <= (field === 'postsPerMarket' ? 100 : 100_000_000)
    })
}

/** A complete one-link proposal must include a usable estimate and all five actions. */
export function isReleaseBrief(value: unknown): value is ReleaseBrief {
  if (!object(value) || !text(value.freeText, 400) || value.freeText.length < 12 || !text(value.genre, 200) ||
      typeof value.targetRegion !== 'string' || value.targetRegion.length > 200 ||
      !text(value.startDate, 10) || !/^\d{4}-\d{2}-\d{2}$/.test(value.startDate)) return false
  const date = new Date(value.startDate)
  if (!Number.isFinite(date.getTime()) || !date.toISOString().startsWith(value.startDate)) return false
  for (const key of ['keywords', 'languages', 'targetCountries']) {
    const items = value[key]
    if (!Array.isArray(items) || !items.length || items.length > (key === 'keywords' ? 8 : 5) ||
      !items.every((item: unknown) => text(item, 60) && (key !== 'targetCountries' || /^[A-Z]{2}$/.test(item)))) return false
  }
  for (const key of ['budgetMinor', 'reserveBps']) {
    const amount = value[key]
    if (typeof amount !== 'number' || !Number.isInteger(amount) || amount < 0 ||
        amount > (key === 'budgetMinor' ? 100_000_000 : 10000)) return false
  }
  if (value.promotion !== undefined && !isPromotion(value.promotion)) return false
  if (!validEstimate(value.estimate)) return false
  const actions = value.actions
  return object(actions) && ['creators', 'plan', 'budget', 'video', 'marketing'].every((key) => text(actions[key], 400) && actions[key].length >= 12 && /[a-z]/i.test(actions[key]))
}

const TASKS = ['release_planning', 'creator_analysis', 'clarification']
/** Whether a message names a TikTok link, which the server reads for one provider credit. */
export function paidLink(text: string): boolean {
  return /(?:^|\s)https?:\/\/(?:(?:www|m)\.)?tiktok\.com(?::(?:80|443))?\//i.test(text.trim())
}

export const FACT_KEYS = ['goal', 'niche', 'region', 'available_time', 'budget'] as const
export const FACT_LABELS: Record<ConversationFact['key'], string> = {
  goal: 'Goal', niche: 'Niche', region: 'Region', available_time: 'Available time', budget: 'Budget',
}

/** Prevent a music brief from being attached to a channel or non-music video. */
function matches(source: SourceObservation, promotion: Promotion): boolean {
  return (source.kind === 'track') === (promotion === 'track')
}

/** Reject partial campaign responses and mismatched project/revision identities. */
export function isIntakeResponse(value: unknown): value is IntakeResponse {
  if (!object(value) || typeof value.task !== 'string' || !TASKS.includes(value.task) ||
      !text(value.reply, 1800) || !text(value.model, 200)) return false
  const source = value.source
  if (source !== null && !isSource(source)) return false
  const unowned = value.projectId === null && value.revisionId === null && value.conversationId === null
  if (value.brief === null) return (!source || source.kind === 'tiktok_profile') && value.sourceToken === null && unowned
  return !!source && value.task === 'release_planning' && text(source.title, 200) && isReleaseBrief(value.brief) &&
    matches(source, value.brief.promotion ?? 'track') &&
    (unowned ? text(value.sourceToken, 32768) : value.sourceToken === null &&
      text(value.projectId, 100) && text(value.revisionId, 100) && text(value.conversationId, 100))
}

/** Check observed fields and URLs before restoring or showing a source. */
function isSource(source: unknown): source is SourceObservation {
  if (!object(source) || (source.kind !== 'track' && source.kind !== 'video' && source.kind !== 'tiktok_profile') ||
    !text(source.provider, 200) || !webUrl(source.url) || typeof source.retrievedAt !== 'string' ||
    !Number.isFinite(Date.parse(source.retrievedAt)) || !Array.isArray(source.missingFields) ||
    !source.missingFields.every((name) => typeof name === 'string')) return false
  if (typeof source.artistRole !== 'string' || !['performer', 'uploader', 'unknown'].includes(source.artistRole)) return false
  if (!['title', 'artist', 'coverUrl', 'album', 'genre', 'releaseDate', 'handle', 'providerId', 'bio', 'followerCount', 'description', 'trackId']
    .every((key) => source[key] === null || typeof source[key] === 'string')) return false
  if (source.coverUrl !== null && !webUrl(source.coverUrl)) return false
  if (source.lyricsSummary !== undefined && source.lyricsSummary !== null && !text(source.lyricsSummary, 400)) return false
  const pages = source.artistSources
  if (pages !== undefined && (!Array.isArray(pages) || pages.length > 3 || !pages.every((page: unknown) =>
    object(page) && text(page.url, 2000) && page.url.startsWith('https://') && !page.url.includes('\\') && webUrl(page.url) &&
    typeof page.title === 'string' && page.title.length <= 500 && text(page.excerpt, 800) &&
    typeof page.observedAt === 'string' && Number.isFinite(Date.parse(page.observedAt))))) return false
  if (source.durationMs !== null && !(typeof source.durationMs === 'number' && Number.isSafeInteger(source.durationMs) && source.durationMs >= 0)) return false
  return true
}

export const DRAFT_STEPS: readonly BriefDraft['next'][] = ['market', 'idea', 'launch', 'content']

/** Check an unfinished brief: a signed token, the observed source and parts with plain values. */
function isDraft(value: unknown): value is BriefDraft {
  if (!object(value) || !text(value.token, 32768) || !isSource(value.source) ||
    !Array.isArray(value.steps) || value.steps.join() !== DRAFT_STEPS.join() || !object(value.parts) ||
    typeof value.next !== 'string' || !DRAFT_STEPS.some((step) => step === value.next) || value.next in value.parts) return false
  if (value.waiting !== undefined && value.waiting !== null && value.waiting !== 'lyrics') return false
  if (value.promotion === null) {
    return value.source.kind === 'video' && value.next === 'market' && !Object.keys(value.parts).length && value.research === null
  }
  if (!isPromotion(value.promotion) || !matches(value.source, value.promotion) || !text(value.source.title, 200)) return false
  const research = value.research
  if (research !== null && (value.promotion !== 'track' || !object(research) || value.next !== 'market' || Object.keys(value.parts).length ||
    !text(research.target, 2000) || typeof research.code !== 'string' || typeof research.message !== 'string' ||
    Boolean(research.code) !== Boolean(research.message) ||
    !(research.jobId === null && !!research.code || text(research.jobId, 36) && /^[a-f0-9-]{36}$/.test(research.jobId)))) return false
  return Object.entries(value.parts).every(([step, part]) => DRAFT_STEPS.some((name) => name === step) && object(part) &&
    Object.entries(part).every(([field, item]) => field === 'estimate' ? step === 'idea' && validEstimate(item) :
      typeof item === 'string' || Number.isSafeInteger(item) ||
      Array.isArray(item) && item.every((entry) => typeof entry === 'string')))
}

/** Accept either the next draft or the finished answer, never both. */
export function parseDraftResponse(value: unknown): BriefDraftResponse {
  if (object(value) && !('result' in value) && isDraft(value.draft)) return { draft: value.draft }
  if (object(value) && !('draft' in value) && isIntakeResponse(value.result)) return { result: value.result }
  throw new DomainError('INVALID_RESPONSE', 'The server returned an invalid brief draft.')
}

/** Keep the most recent complete turns within the model's request limits. */
export function chatContext(history: IntakeMessage[], content: string): IntakeMessage[] {
  const messages: IntakeMessage[] = [{ role: 'user', content }]
  let length = content.length
  for (let i = history.length - 2; i >= 0 && messages.length < 15; i -= 2) {
    length += history[i].content.length + history[i + 1].content.length
    if (length > 8000) break
    messages.unshift(history[i], history[i + 1])
  }
  return messages
}

/** Surface malformed responses without fabricating a board or project. */
export function parseIntakeResponse(value: unknown): IntakeResponse {
  if (!isIntakeResponse(value)) throw new DomainError('INVALID_RESPONSE', 'The server returned invalid release data.')
  return value
}

/** Validate one stored fact; only declared keys and bounded values are accepted. */
export function isFact(value: unknown): value is ConversationFact {
  return object(value) && FACT_KEYS.some((key) => key === value.key) && typeof value.value === 'string' && value.value.length > 0 &&
    value.value.length <= 120 && (value.quote === null || typeof value.quote === 'string') && typeof value.edited === 'boolean'
}

/** Validate a history entry before listing it. */
function isSummary(value: unknown): value is ConversationSummary {
  return object(value) && typeof value.id === 'string' && typeof value.title === 'string' &&
    [value.createdAt, value.updatedAt].every((at) => typeof at === 'string' && Number.isFinite(Date.parse(at))) &&
    typeof value.messageCount === 'number' && Number.isInteger(value.messageCount) && value.messageCount >= 0
}

/** Validate a stored conversation: alternating messages, known facts and observed sources. */
export function isConversation(value: unknown): value is Conversation {
  if (!object(value)) return false
  if (value.release !== null && (!isIntakeResponse(value.release) || !value.release.brief || value.release.conversationId !== value.id)) return false
  return (value.task === null || typeof value.task === 'string' && TASKS.includes(value.task)) &&
    Array.isArray(value.messages) && value.messages.length === value.messageCount &&
    value.messages.every((message, index) => object(message) && message.role === (index % 2 === 0 ? 'user' : 'assistant') &&
      typeof message.content === 'string' && message.content.length > 0 && (message.model === null || typeof message.model === 'string')) &&
    Array.isArray(value.facts) && value.facts.every(isFact) && Array.isArray(value.sources) && value.sources.every(isSource) &&
    Array.isArray(value.askedQuestions) && value.askedQuestions.every((question) => typeof question === 'string') && isSummary(value)
}

/** Surface a malformed conversation as an explicit failure. */
export function parseConversation(value: unknown): Conversation {
  if (!isConversation(value)) throw new DomainError('INVALID_RESPONSE', 'The server returned an invalid conversation.')
  return value
}

/** Surface a malformed conversation history as an explicit failure. */
export function parseConversationList(value: unknown): ConversationSummary[] {
  if (!object(value) || !Array.isArray(value.conversations) || !value.conversations.every(isSummary)) {
    throw new DomainError('INVALID_RESPONSE', 'The server returned an invalid conversation list.')
  }
  return value.conversations
}

/** The latest answer of a conversation, or null before the server has answered a turn. */
export function conversationResult(conversation: Conversation): IntakeResponse | null {
  if (conversation.release) return conversation.release
  const last = conversation.messages.at(-1)
  if (!conversation.task || last?.role !== 'assistant' || !last.model) return null
  return { task: conversation.task, reply: last.content, model: last.model, source: conversation.sources.at(-1) ?? null,
    sourceToken: null, brief: null, projectId: null, revisionId: null, conversationId: null }
}
