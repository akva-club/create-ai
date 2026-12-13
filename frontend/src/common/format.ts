// Formatting without precision loss: counters are decimal strings via BigInt, money is cents.

const UNITS: [bigint, string][] = [
  [1_000_000_000n, 'B'],
  [1_000_000n, 'M'],
  [1_000n, 'K'],
]

const REGIONS = new Intl.DisplayNames(['en'], { type: 'region' })

/** Display the English region name or the supplied country code if it is unknown. */
export function countryName(code: string): string {
  return /^[A-Z]{2}$/.test(code) ? REGIONS.of(code) ?? code : code
}

/** "1900000" → "1.9M"; null → "—". */
export function compact(v: string | null): string {
  if (v == null) return '—'
  const n = BigInt(v.split('.')[0])
  for (const [base, label] of UNITS) {
    if (n >= base) {
      const tenths = (n * 10n) / base
      const whole = tenths / 10n
      const frac = tenths % 10n
      return `${whole}${frac ? '.' + frac : ''}${label}`
    }
  }
  return v
}

/** Cents → "450.00 EUR". */
export function euro(minor: number | null): string {
  if (minor == null) return '—'
  return (minor / 100).toLocaleString('en-GB', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + ' EUR'
}

/** 0.053 → "5.3%". */
export function pct(share: number | null): string {
  if (share == null) return '—'
  return (share * 100).toLocaleString('en-GB', { maximumFractionDigits: 1 }) + '%'
}

export function shortDate(iso: string | null): string {
  if (!iso) return '—'
  return new Date(iso).toLocaleDateString('en-GB', { day: '2-digit', month: '2-digit', year: 'numeric' })
}

/** Format a search or snapshot time in the viewer's time zone. */
export function shortDateTime(iso: string): string {
  return new Date(iso).toLocaleString('en-GB', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
}

export const STATUS_LABEL: Record<string, string> = {
  RUNNING: 'Loading',
  LIVE: 'Fresh data',
  CACHED: 'Cached',
  EMPTY: 'Empty',
  PARTIAL: 'Partial',
  MIXED: 'Mixed',
  FAILED: 'Failed',
  SAVED_DATA: 'Saved data',
  OLLAMA: 'Ollama',
  GENERATED: 'Generated',
  RENDERING: 'Rendering',
  QUEUED: 'Queued',
  READY: 'Ready',
  API: 'Fresh data',
  NOT_RUN: 'Not run',
}

/** Deterministic hue from a string, for covers and avatars. */
export function hue(s: string): number {
  let h = 0
  for (const ch of s) h = (h * 31 + ch.charCodeAt(0)) % 360
  return h
}

export const initials = (s: string) => s.replace(/[^\p{L}\p{N}]+/gu, ' ').trim().split(' ').slice(0, 2).map((w) => w[0]?.toUpperCase()).join('')

/** Format a moment as the YYYY-MM-DD date of the browser's time zone. */
export function localDate(moment: Date): string {
  return [moment.getFullYear(), moment.getMonth() + 1, moment.getDate()].map((part, index) => String(part).padStart(index ? 2 : 4, '0')).join('-')
}
