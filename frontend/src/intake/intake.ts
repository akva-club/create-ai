import { DomainError } from '../api/errors.ts'
import type { Conversation, ConversationFact, ConversationSummary, IntakeMessage, IntakeResponse, SourceObservation } from '../api/types.ts'

/** Recognize transport objects without accepting null or arrays. */
function object(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** Require public web URLs before displaying source links or images. */
function webUrl(value: unknown): boolean {
  if (typeof value !== 'string') return false
  try {
    const url = new URL(value)
    return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password
  } catch {
    return false
  }
}

const TASKS = ['release_planning', 'creator_analysis', 'clarification']
export const FACT_KEYS = ['goal', 'niche', 'region', 'available_time', 'budget'] as const
export const FACT_LABELS: Record<ConversationFact['key'], string> = {
  goal: 'Goal', niche: 'Niche', region: 'Region', available_time: 'Available time', budget: 'Budget',
}

/** Validate confirmed model output and source fields before rendering or restoring drafts. */
export function isIntakeResponse(value: unknown): value is IntakeResponse {
  if (!object(value) || typeof value.task !== 'string' || !TASKS.includes(value.task) ||
    typeof value.reply !== 'string' || !value.reply || value.reply.length > 1800 || typeof value.model !== 'string' || !value.model) return false
  return value.source === null || isSource(value.source)
}

/** Require observed source fields to be the declared types and every link to be a web URL. */
function isSource(source: unknown): source is SourceObservation {
  if (!object(source) || typeof source.kind !== 'string' || !['track', 'tiktok_profile'].includes(source.kind) ||
    typeof source.provider !== 'string' || !webUrl(source.url) || typeof source.retrievedAt !== 'string' ||
    !Number.isFinite(Date.parse(source.retrievedAt)) || !Array.isArray(source.missingFields) ||
    !source.missingFields.every((name) => typeof name === 'string')) return false
  if (!['title', 'artist', 'coverUrl', 'album', 'genre', 'releaseDate', 'handle', 'providerId', 'bio', 'followerCount']
    .every((key) => source[key] === null || typeof source[key] === 'string')) return false
  if (source.coverUrl !== null && !webUrl(source.coverUrl)) return false
  return source.durationMs === null || typeof source.durationMs === 'number' && Number.isInteger(source.durationMs) && source.durationMs >= 0
}

// POST /api/intake/ limits (docs/intake.md): at most 15 messages and 8000 characters in all; 2000 per message.
const INTAKE_MESSAGES = 15
const INTAKE_CHARS = 8000
export const INTAKE_MESSAGE_CHARS = 2000

/** The latest alternating turns that fit the intake limits, starting with a user message; the last one must be the user's. */
export function intakeWindow(all: IntakeMessage[]): IntakeMessage[] {
  const size = (from: number) => all.slice(from).reduce((n, m) => n + m.content.length, 0)
  let from = Math.max(0, all.length - INTAKE_MESSAGES)
  while (from < all.length - 1 && (all[from].role !== 'user' || size(from) > INTAKE_CHARS)) from++
  return all.slice(from)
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
  const last = conversation.messages.at(-1)
  if (!conversation.task || last?.role !== 'assistant' || !last.model) return null
  return { task: conversation.task, reply: last.content, model: last.model, source: conversation.sources.at(-1) ?? null }
}

/** Surface malformed intake responses as explicit failures, without substitute answers. */
export function parseIntakeResponse(value: unknown): IntakeResponse {
  if (!isIntakeResponse(value)) throw new DomainError('INVALID_RESPONSE', 'The server returned invalid task analysis.')
  return value
}
