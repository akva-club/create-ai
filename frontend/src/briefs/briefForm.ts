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

/** Brief interview questions: one per BriefInput field, in conversation order. */
export const BRIEF_QUESTIONS: [keyof BriefForm, string][] = [
  ['freeText', 'Tell me about the release: the mood, the story, who it is for.'],
  ['genre', 'What genre is it?'],
  ['keywords', 'Give me a few keywords or hashtags for the creator search, comma-separated.'],
  ['languages', 'Which languages should the creators speak?'],
  ['region', 'Which region are you targeting? Say "skip" if it does not matter.'],
  ['countries', 'Which countries are you targeting? Two-letter codes, like UA, PL.'],
  ['budget', 'What is the total budget in EUR?'],
  ['reserve', 'How much of it stays in reserve, in %?'],
  ['startDate', 'When should the campaign start? YYYY-MM-DD.'],
]

/** Validate one guided form answer and select the next field; no inference is performed. */
export function advanceBrief(f: BriefForm, step: number, answer: string): { form: BriefForm; step: number; reply: string } {
  const [k] = BRIEF_QUESTIONS[step]
  const value = k === 'region' && /^(skip|no|none|-)$/i.test(answer.trim()) ? '' : answer
  const form = { ...f, [k]: value }
  const err = parseBrief(form).errors[k]
  if (err) return { form: f, step, reply: `${err} ${BRIEF_QUESTIONS[step][1]}` }
  const next = BRIEF_QUESTIONS[step + 1]
  return { form, step: step + 1, reply: next ? next[1] : 'That covers the brief. Here is what I got:' }
}
