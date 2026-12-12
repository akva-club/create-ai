import type { BriefInput, BudgetEstimate, BudgetAdvice, BudgetEditInput, BudgetPlan, CreatorPackageInput, PaymentStatus, Project } from '../../api/types'
import { euro } from '../../common/format.ts'

export type Draft = Omit<BudgetEditInput, 'version'>
export const categories = ['creators', 'ads', 'production', 'promo'] as const
export type Category = typeof categories[number]
export type Split = Record<Category, number>
export const names: Record<Category, string> = {
  creators: 'Creators', ads: 'Spark Ads', production: 'Production', promo: 'Promo pages',
}
export const statuses: PaymentStatus[] = ['Planned', 'Quoted', 'Committed', 'Paid']
export const presets: Record<BudgetAdvice['strategy'], Split> = {
  'Organic first': { creators: 65, ads: 0, production: 35, promo: 0 },
  Balanced: { creators: 50, ads: 20, production: 20, promo: 10 },
  'Paid push': { creators: 25, ads: 60, production: 10, promo: 5 },
}
export const maxMoney = 100_000_000

/** Identify a preset from its four percentages, including after custom changes. */
export function strategy(plan: Split): string {
  return Object.entries(presets).find(([, split]) => categories.every(key => plan[key] === split[key]))?.[0] ?? 'Custom'
}

/** Cumulative integer rounding matches the server, including fractional cents. */
export function allocate(plan: Split, available: number): Split {
  const limits = {} as Split
  let offset = 0
  for (const key of categories) {
    const end = offset + plan[key]
    limits[key] = Math.floor(available * end / 100) - Math.floor(available * offset / 100)
    offset = end
  }
  return limits
}

/** Move a single slider and distribute the remaining percentage over the other categories. */
export function redistribute(plan: Split, key: Category, value: number): Split {
  const others = categories.filter(k => k !== key)
  const span = 100 - plan[key]
  let previous = 0
  let cumulative = 0
  const next = { ...plan, [key]: value }
  for (const other of others) {
    cumulative += span ? plan[other] : 1
    const end = Math.round(cumulative * (100 - value) / (span || others.length))
    next[other] = end - previous
    previous = end
  }
  return next
}

/** A zero fee is an explicit agreement. With no final rate the quote is provisioned. */
export function cost(item: CreatorPackageInput): number | null {
  return item.rateMinor ?? item.quoteMinor
}

export function confirmed(status: PaymentStatus): boolean {
  return status === 'Committed' || status === 'Paid'
}

/** Round the proposed creator cap up to a whole share and distribute the remaining points. */
function initialSplit(available: number, estimate?: BudgetEstimate | null): Split {
  if (!estimate || !available) return available <= 10000 ? presets['Organic first'] : presets.Balanced
  const creators = Math.ceil(100 * (available - estimate.productionMinor - estimate.promotionMinor) / available)
  const production = Math.min(100 - creators, Math.round(100 * estimate.productionMinor / available))
  return { creators, production, ads: 100 - creators - production, promo: 0 }
}

/** Open an editable copy independent of the saved project and of the other board cards. */
export function draftFor({ budgetMinor, reserveBps, estimate }: BriefInput & { estimate?: BudgetEstimate | null }, project?: Project): Draft {
  const budget = project?.budget
  const available = budgetMinor - Math.ceil(budgetMinor * reserveBps / 10000)
  const known = budget?.knownCostsMinor ?? 0
  const initial = initialSplit(available, estimate)
  const split = !budget?.plan && available && known > Math.floor(available * initial.creators / 100)
    ? redistribute(initial, 'creators', Math.ceil(known * 100 / available)) : initial
  return {
    budgetMinor, reserveBps,
    plan: budget?.plan ?? { ...split, expenses: [], adCpmMinor: null, soundBps: null, streamBps: null },
    packages: (project?.shortlist ?? []).map(({ handle: _handle, ...row }) => row),
  }
}

export interface Totals {
  available: number
  reserve: number
  limits: Split
  used: Split
  byStatus: Record<PaymentStatus, number>
  remaining: number
  unknown: number
  issues: string[]
}

/** Preview package, expense and status totals without adding quotes twice. */
export function summarize(draft: Draft): Totals {
  const { plan, packages, budgetMinor, reserveBps } = draft
  const reserve = Math.ceil(budgetMinor * reserveBps / 10000)
  const available = budgetMinor - reserve
  const limits = allocate(plan, available)
  const used = { creators: 0, ads: 0, production: 0, promo: 0 }
  const byStatus = { Planned: 0, Quoted: 0, Committed: 0, Paid: 0 }
  const issues: string[] = []
  let unknown = 0
  for (const row of packages) {
    if (confirmed(row.paymentStatus) && (row.rateMinor === null || !row.included)) issues.push('Include every confirmed creator and enter their agreed rate.')
    if (row.paymentStatus === 'Quoted' && row.quoteMinor === null) issues.push('Enter a quote for every quoted creator.')
    if (!Number.isInteger(row.posts) || row.posts < 1 || row.posts > 100) issues.push('Enter 1–100 videos per creator.')
    if (!row.included) continue
    const amount = cost(row)
    if (amount === null) unknown++
    used.creators += amount ?? 0
    byStatus[row.paymentStatus] += amount ?? 0
  }
  for (const expense of plan.expenses) {
    if (!expense.title.trim()) issues.push('Give each expense a name.')
    used[expense.category] += expense.amountMinor
    byStatus[expense.status] += expense.amountMinor
  }
  for (const key of categories) {
    if (used[key] > limits[key]) issues.push(`${names[key]} exceeds its allocation by ${euro(used[key] - limits[key])}.`)
  }
  return { available, reserve, limits, used, byStatus, remaining: available - Object.values(used).reduce((a, b) => a + b, 0), unknown, issues: [...new Set(issues)] }
}

interface Day {
  date: string
  action: string
  amount: number
  details: string[]
}

/** Schedule exact expense entries, then spread unused envelopes over the release week. */
export function timeline(start: string, draft: Draft, totals: Totals): Day[] {
  const actions = [
    'Film two openings', 'Cut a second version', 'Share the hook', 'Invite a response',
    'Compare the posts', totals.limits.ads ? 'Test the stronger cut' : 'Post a reply video',
    totals.limits.ads ? 'Review paid results' : 'Share a fan remix',
  ]
  const days = actions.map((action, index): Day => ({
    date: new Date(Date.parse(start) + 86400000 * index).toISOString().slice(0, 10), action, amount: 0, details: [],
  }))
  const add = (day: number, title: string, amount: number): void => {
    days[day].amount += amount
    days[day].details.push(title)
  }
  for (const expense of draft.plan.expenses) add(expense.day - 1, expense.title, expense.amountMinor)
  const slots = { production: [0, 1], creators: [2, 3], ads: [5, 6], promo: [3] }
  for (const row of draft.packages) {
    if (!row.included || !row.deadline) continue
    const day = days.findIndex(d => d.date === row.deadline)
    if (day >= 0) add(day, 'Creator delivery', cost(row) ?? 0)
  }
  const scheduled = days.reduce((sum, day) => sum + day.amount, 0) - draft.plan.expenses.reduce((n, e) => n + e.amountMinor, 0)
  for (const key of categories) {
    let left = Math.max(0, totals.limits[key] - (key === 'creators' ? scheduled : totals.used[key]))
    slots[key].forEach((day, i) => {
      const amount = Math.floor(left / (slots[key].length - i))
      if (amount) add(day, names[key], amount)
      left -= amount
    })
  }
  return days
}

export type EditPlan = (changes: Partial<BudgetPlan>) => void
