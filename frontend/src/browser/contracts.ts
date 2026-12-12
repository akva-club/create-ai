import type { BrowserJob } from '../api/types'
import { DomainError } from '../api/errors'

export const TERMINAL_BROWSER_STATES = new Set(['SUCCEEDED', 'FAILED', 'CANCELLED', 'EXPIRED'])
const STATUSES = new Set([...TERMINAL_BROWSER_STATES, 'QUEUED', 'RUNNING', 'PAUSED', 'WAITING_FOR_USER'])

/** Recognize an untrusted JSON object without accepting arrays or null. */
export function browserObject(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

/** Reject malformed state and unsafe source links before displaying an operation. */
export function parseBrowserJob(value: unknown): BrowserJob {
  if (!browserObject(value) || typeof value.id !== 'string' || typeof value.target !== 'string' ||
    typeof value.status !== 'string' || !STATUSES.has(value.status) || !Number.isInteger(value.epoch) ||
    !Number.isInteger(value.sequence) || typeof value.deadline !== 'string' || !Number.isFinite(Date.parse(value.deadline)) ||
    typeof value.code !== 'string' || typeof value.message !== 'string' || !Array.isArray(value.captures) ||
    value.captures.some((capture: unknown) => {
      if (!browserObject(capture) || !['id', 'title', 'text', 'hash', 'observedAt', 'parserVersion', 'url'].every((field) => typeof capture[field] === 'string')) return true
      try {
        const url = new URL(String(capture.url))
        return url.protocol !== 'https:' || !!url.username || !!url.password
      } catch { return true }
    })) throw new DomainError('INVALID_RESPONSE', 'The server returned invalid browser state.')
  return value as unknown as BrowserJob
}
