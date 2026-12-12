import { DomainError } from '../api/errors.ts'
import type { IntakeResponse } from '../api/types.ts'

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

/** Surface malformed intake responses as explicit failures, without substitute answers. */
export function parseIntakeResponse(value: unknown): IntakeResponse {
  if (!isIntakeResponse(value)) throw new DomainError('INVALID_RESPONSE', 'The server returned invalid task analysis.')
  return value
}
