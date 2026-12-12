import type { CreatorMatch, CreatorPackageInput, Project } from '../../api/types'
import { confirmed, cost, type Draft } from './planner.ts'

type Observation = Pick<CreatorMatch, 'medianEr' | 'medianViews' | 'contentFitScore'> & {
  sample: number[]
  targetShare: number | null
  followers: string | null
}
export type Evidence = Map<string, Observation>
export type Goal = 'Reach' | 'Content fit' | 'Audience fit' | 'Value'

/** One saved observation per person, newest first. Historical briefs never supply a fit score. */
export function evidenceFor(project: Project): Evidence {
  const evidence: Evidence = new Map()
  const remaining = new Set(project.shortlist.map(row => row.creatorId))
  const markets = new Set(project.brief?.targetCountries)
  for (const search of project.searches) {
    if (!remaining.size) break
    if (search.briefRevisionId !== project.brief?.id) continue
    for (const match of search.matches) {
      if (!remaining.delete(match.creatorId) || match.inactive) continue
      const audience = project.audiences.find(a => a.creatorId === match.creatorId && a.verification === 'PROVIDER_ESTIMATE')
      const observed = audience?.countries.filter(country => markets.has(country.countryCode))
      evidence.set(match.creatorId, {
        medianEr: match.medianEr, medianViews: match.medianViews, contentFitScore: match.contentFitScore,
        sample: match.videos.map(v => count(v.views)).filter((v): v is number => v !== null).sort((a, b) => a - b),
        targetShare: observed?.length ? observed.reduce((n, c) => n + c.share, 0) : null,
        followers: match.profile.followerCount,
      })
    }
  }
  return evidence
}

/** Skip absent and unsafe counts instead of rounding very large provider counters. */
function count(value: string | null): number | null {
  if (!value) return null
  const n = Number(value)
  return n >= 0 && n <= Number.MAX_SAFE_INTEGER / 300 && Number.isFinite(n) ? n : null
}

/** Multiply the saved per-video median by the package size. */
export function viewsFor(match: Observation | undefined, row: CreatorPackageInput): number | null {
  const median = match && count(match.medianViews)
  return median == null ? null : Math.round(median * row.posts)
}

/** Exhaust at most eight subsets. Protect agreements and exclude unknown costs and evidence. */
export function optimize(rows: CreatorPackageInput[], evidence: Evidence, cap: number, goal: Goal, smallOnly = false): CreatorPackageInput[] | null {
  let best: { score: number; spend: number; views: number; mask: number } | null = null
  for (let mask = 1; mask < 2 ** rows.length; mask++) {
    let spend = 0, views = 0, fit = 0, audience = 0, measured = 0, valid = true
    rows.forEach((row, i) => {
      const fixed = confirmed(row.paymentStatus)
      if (!(mask & (1 << i))) {
        if (fixed) valid = false
        return
      }
      const amount = cost(row)
      const match = evidence.get(row.creatorId)
      const reach = viewsFor(match, row)
      const share = match?.targetShare
      const eligible = goal === 'Audience fit' ? share != null : goal === 'Content fit' ? !!match : !!reach
      const sizeMatches = !smallOnly || (match?.followers != null && Number(match.followers) < 100000)
      if (amount === null || (!fixed && (!eligible || !sizeMatches))) valid = false
      if (share != null) {
        audience += share
        measured++
      }
      spend += amount ?? 0
      views += reach ?? 0
      fit += match?.contentFitScore ?? 0
    })
    if (!valid || spend > cap) continue
    if (goal === 'Audience fit' && !measured) continue
    const score = {
      Reach: views, 'Content fit': fit, 'Audience fit': audience / Math.max(1, measured),
      Value: spend ? views / spend : views ? Infinity : 0,
    }[goal]
    if (!best || score > best.score || (score === best.score && (spend < best.spend || (spend === best.spend && views > best.views)))) {
      best = { score, spend, views, mask }
    }
  }
  const selected = best?.mask
  return selected ? rows.map((row, i) => ({ ...row, included: !!(selected & (1 << i)) })) : null
}

export interface Scenario {
  label: string
  views: number | null
  cpm: number | null
  engagements: number | null
  soundUses: number | null
  costPerUse: number | null
  streams: number | null
}

/** Interpolate between neighboring ordered observations when a quartile falls between videos. */
function quartile(sample: number[], fraction: number): number | null {
  if (sample.length < 3) return null
  const position = (sample.length - 1) * fraction
  const low = Math.floor(position)
  return sample[low] + (sample[Math.ceil(position)] - sample[low]) * (position - low)
}

/** Model creator posts only. Range uses empirical quartiles and requires enough saved videos. */
export function forecast(draft: Draft, evidence: Evidence): Scenario[] {
  const rows = draft.packages.filter(row => row.included)
  const { soundBps, streamBps } = draft.plan
  return ['Lower quartile', 'Median', 'Upper quartile'].map((label, index) => {
    let views = 0, engagements = 0, spend = 0
    let hasViews = rows.length > 0, hasEr = true, hasCost = true
    for (const row of rows) {
      const match = evidence.get(row.creatorId)
      const estimate = quartile(match?.sample ?? [], index === 0 ? 0.25 : 0.75)
      const projected = index === 1 ? viewsFor(match, row) : estimate === null ? null : Math.round(estimate * row.posts)
      if (projected === null) hasViews = false
      if (match?.medianEr == null) hasEr = false
      if (cost(row) === null) hasCost = false
      views += projected ?? 0
      engagements += (projected ?? 0) * (match?.medianEr ?? 0)
      spend += cost(row) ?? 0
    }
    const convert = (bps: number | null): number | null => hasViews && bps != null ? Math.round(views * (bps / 10000)) : null
    const soundUses = convert(soundBps)
    return {
      label, views: hasViews ? views : null, engagements: hasViews && hasEr ? Math.round(engagements) : null,
      cpm: hasViews && hasCost && views ? Math.round(spend * 1000 / views) : null,
      soundUses, costPerUse: hasCost && soundUses ? Math.round(spend / soundUses) : null, streams: convert(streamBps),
    }
  })
}
