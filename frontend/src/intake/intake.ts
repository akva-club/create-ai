import { DomainError } from '../api/errors.ts'
import type { IntakeMessage, IntakeResponse } from '../api/types.ts'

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

/** Validate confirmed model output and source fields before rendering or restoring drafts. */
export function isIntakeResponse(value: unknown): value is IntakeResponse {
  if (!object(value) || typeof value.task !== 'string' || !['release_planning', 'creator_analysis', 'clarification'].includes(value.task) ||
    typeof value.reply !== 'string' || !value.reply || value.reply.length > 1800 || typeof value.model !== 'string' || !value.model) return false
  const source = value.source
  if (source === null) return true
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

/** Surface malformed intake responses as explicit failures, without substitute answers. */
export function parseIntakeResponse(value: unknown): IntakeResponse {
  if (!isIntakeResponse(value)) throw new DomainError('INVALID_RESPONSE', 'The server returned invalid task analysis.')
  return value
}
