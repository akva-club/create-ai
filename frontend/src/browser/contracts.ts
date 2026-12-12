import type { BrowserJob } from '../api/types'
import { DomainError } from '../api/errors.ts'

export const TERMINAL_BROWSER_STATES = new Set(['SUCCEEDED', 'FAILED', 'CANCELLED', 'EXPIRED'])
const STATUSES = new Set([...TERMINAL_BROWSER_STATES, 'QUEUED', 'RUNNING', 'PAUSED', 'WAITING_FOR_USER'])

/** Recognize an untrusted JSON object without accepting arrays or null. */
export function browserObject(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

/** Show the readable query in the address bar without exposing URL encoding or tracking parameters. */
export function browserTarget(target: string): string {
  if (!target.startsWith('https://www.google.com/search?')) return target
  const query = new URL(target).searchParams.get('q')
  return query ? `Google · ${query}` : target
}

export interface PointerPosition { left: number; top: number }

/** Project the worker's bounded Chromium viewport onto the displayed image. */
export function pointerPosition(data: Record<string, unknown>): PointerPosition | null {
  const { x, y } = data
  if (typeof x !== 'number' || typeof y !== 'number' || !(x >= 0 && x < 1280 && y >= 0 && y < 800)) return null
  return { left: x / 1280 * 100, top: y / 800 * 100 }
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
