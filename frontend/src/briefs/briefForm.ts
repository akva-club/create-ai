import type { BriefInput } from '../api/types'

/** Brief form fields as typed text; only parseBrief turns them into BriefInput. */
export interface BriefForm {
  freeText: string
  genre: string
  keywords: string
  languages: string
  countries: string
  region: string
  budget: string
  reserve: string
  startDate: string
}

export type BriefErrors = Partial<Record<keyof BriefForm, string>>

export const EMPTY_BRIEF: BriefForm = { freeText: '', genre: '', keywords: '', languages: '', countries: '', region: '', budget: '', reserve: '', startDate: '' }

const MAX_BUDGET_MINOR = 100_000_000
const MAX_KEYWORDS = 20

/** List split by comma/semicolon/newline: trimmed, without empty entries and duplicates. */
export const splitList = (s: string) => [...new Set(s.split(/[,;\n]/).map((x) => x.trim()).filter(Boolean))]

const regions = new Intl.DisplayNames(['en'], { type: 'region', fallback: 'none' })
// shortcut: a "known region" per ICU rather than an exact ISO 3166-1 table (EU/UN pass too); the backend validates finally.
export const countryName = (code: string) => (/^[A-Z]{2}$/.test(code) && code !== 'ZZ' ? regions.of(code) : undefined)

/** Decimal number with ≤ 2 fractional digits → integer ×100 (EUR → cents, % → bps) without float error. */
export function hundredths(s: string): number | null {
  const t = s.replace(/[\s ]/g, '').replace(',', '.')
  if (!/^\d+(\.\d{1,2})?$/.test(t)) return null
  const [whole, frac = ''] = t.split('.')
  return Number(whole) * 100 + Number(frac.padEnd(2, '0'))
}

function validDate(s: string) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(s)) return false
  const d = new Date(`${s}T00:00:00Z`)
  return !Number.isNaN(d.getTime()) && d.toISOString().startsWith(s)
}

/** saveBrief rules from the API contract. Critical fields come only from form fields, not from free text. */
export function parseBrief(f: BriefForm): { input: BriefInput | null; errors: BriefErrors } {
  const e: BriefErrors = {}
  const genre = f.genre.trim()
  if (!genre) e.genre = 'Enter a genre.'

  const keywords = splitList(f.keywords.replace(/(^|[,;\s])#/g, '$1'))
  if (!keywords.length) e.keywords = 'Add at least one keyword.'
  else if (keywords.length > MAX_KEYWORDS) e.keywords = `Max ${MAX_KEYWORDS} keywords, now ${keywords.length}.`

  const languages = splitList(f.languages)
  if (!languages.length) e.languages = 'Add at least one language.'

  const countries = splitList(f.countries.toUpperCase())
  const bad = countries.filter((c) => !countryName(c))
  if (!countries.length) e.countries = 'Add at least one country.'
  else if (bad.length) e.countries = `Unknown code: ${bad.join(', ')}.`

  const budgetMinor = hundredths(f.budget)
  if (!f.budget.trim()) e.budget = 'Enter a budget in EUR.'
  else if (budgetMinor == null) e.budget = 'A number, max 2 decimals.'
  else if (budgetMinor > MAX_BUDGET_MINOR) e.budget = 'Max 1 000 000 EUR.'

  const reserveBps = hundredths(f.reserve)
  if (!f.reserve.trim()) e.reserve = 'Enter a reserve (0 is ok).'
  else if (reserveBps == null) e.reserve = 'A number, max 2 decimals.'
  else if (reserveBps > 10_000) e.reserve = 'Max 100 %.'

  if (!f.startDate) e.startDate = 'Pick a start date.'
  else if (!validDate(f.startDate)) e.startDate = 'Not a real date.'

  if (Object.keys(e).length) return { input: null, errors: e }
  return {
    input: { freeText: f.freeText.trim(), genre, keywords, languages, targetCountries: countries, targetRegion: f.region.trim(), budgetMinor: budgetMinor!, reserveBps: reserveBps!, startDate: f.startDate },
    errors: e,
  }
}
