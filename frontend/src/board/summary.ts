import { creatorResults } from '../creators/results.ts'
import { strategy } from '../creators/budget/planner.ts'
import type { BriefRevision, Project, ReleaseBrief } from '../api/types'
import { STATUS_LABEL, euro, shortDate } from '../common/format.ts'

// Card figures derived from the saved project; kept free of React so `npm run check:summary` can run them in Node.

type Tile = [string, string]

/** What a section card shows: three key figures and a one-line status. */
export interface Summary {
  tiles: Tile[]
  peek: [string, string]
}

const SHORTLIST_MAX = 3

/** Creators: search count, the latest search result and shortlist fill. */
export function creators(p: Project | null, brief?: ReleaseBrief | BriefRevision | null): Summary {
  const last = p?.searches[0]
  const shortlist = p?.shortlist.length ?? 0
  if (!last && brief?.actions) return {
    tiles: [['Markets', brief.targetCountries.join(', ')], ['Languages', brief.languages.join(', ')], ['Shortlist', `${shortlist}/${SHORTLIST_MAX}`]],
    peek: ['Creator fit', brief.actions.creators],
  }
  return {
    tiles: [['Searches', String(p?.searches.length ?? 0)], ['Latest', last ? `${creatorResults(last).matches.length} qualified` : '—'], ['Shortlist', `${shortlist}/${SHORTLIST_MAX}`]],
    peek: !p?.brief && !brief ? ['No searches yet', 'a brief comes first'] : !last ? ['No searches yet', p ? 'run the first search' : 'discuss creator fit'] : [`“${last.query}”`, `${STATUS_LABEL[last.status] ?? last.status} · ${shortDate(last.createdAt)}`],
  }
}

/** Content plan: coverage of the latest generated campaign. */
export function plan(p: Project | null, brief?: ReleaseBrief | BriefRevision | null): Summary {
  const run = p?.campaigns[0]
  const result = run?.result
  const days = result?.options?.days ?? new Set(result?.planItems.map((i) => i.dayOffset)).size
  const count = result?.planItems.length ?? 0
  return {
    tiles: [['Days', String(days)], ['Posts', run?.status === 'DRAFT' ? `${count}/${result?.targetPosts}` : String(count)], ['Scripts', String(result?.videoScripts.length ?? 0)]],
    peek: !run && brief?.actions ? ['Proposed sequence', brief.actions.plan] : !run ? ['No content plan yet', !p?.brief && !brief ? 'missing: brief' : 'ready to generate from the brief'] : [run.status === 'DRAFT' ? 'Continue plan' : result ? 'Plan generated' : STATUS_LABEL[run.status] ?? run.status, shortDate(run.createdAt)],
  }
}

/** Budget: the brief budget against known creator rates. */
export function budget(p: Project | null, brief?: ReleaseBrief | BriefRevision | null): Summary {
  const b = p?.budget
  if (b?.plan) return {
    tiles: [['Saved budget', euro(b.budgetMinor)], ['Remaining', euro(b.remainingMinor)], ['Unknown rates', String(b.unknownRates)]],
    peek: [b.budgetMinor === b.reserveMinor ? 'Organic launch' : strategy(b.plan), b.unknownRates
      ? `${b.unknownRates} unpriced · ${euro(b.remainingMinor)} before quotes`
      : `${euro(b.remainingMinor)} remaining · ${euro(b.reserveMinor)} reserve`],
  }
  if (brief?.actions && (!b || !p?.shortlist.length || b.budgetMinor !== brief.budgetMinor)) return {
    tiles: [['Estimate', euro(brief.budgetMinor)], ['Reserve', `${brief.reserveBps / 100}%`], ['Currency', 'EUR']],
    peek: [euro(brief.budgetMinor), brief.actions.budget],
  }
  return {
    tiles: [[brief?.actions ? 'Estimate' : 'Budget', euro(b?.budgetMinor ?? null)], ['Remaining', euro(b?.remainingMinor ?? null)], ['Unknown rates', String(b?.unknownRates ?? 0)]],
    peek: !b ? ['Budget not set', 'it comes from the brief'] : b.withinKnownBudget ? ['Within budget', `reserve ${euro(b.reserveMinor)}`] : ['Over budget', `known costs ${euro(b.knownCostsMinor)}`],
  }
}

/** Show the latest research sample and ideas, or the release's saved production history. */
export function video(p: Project | null, brief?: ReleaseBrief | BriefRevision | null): Summary {
  const research = p?.ideaResearchRuns.length ?? 0
  const templates = p?.videoTemplates.length ?? 0
  const render = p?.videoRenders[0]
  if (!render && !templates) {
    const last = p?.ideaResearchRuns[0]
    const sample = last?.data
    return {
      tiles: [['Research', String(research)], ['Videos', String(sample?.stats.sampleSize ?? 0)], ['Ideas', String(sample?.ideas.length ?? 0)]],
      peek: last ? [STATUS_LABEL[last.status] ?? last.status, shortDate(last.createdAt)]
        : brief?.actions ? ['Video concept', brief.actions.video] : ['No research yet', 'start with the brief'],
    }
  }
  return {
    tiles: [['Research', String(research)], ['Templates', String(templates)], ['Renders', String(p?.videoRenders.length ?? 0)]],
    peek: render ? [`Render ${STATUS_LABEL[render.status] ?? render.status}`, shortDate(render.createdAt)] : [`${templates} template${templates === 1 ? '' : 's'}`, 'no render yet'],
  }
}

/** Show the proposed channel test and distinguish it from executed activity. */
export function marketing(_project?: Project | null, brief?: ReleaseBrief | BriefRevision | null): Summary {
  if (brief?.actions) return {
    tiles: [['Test markets', brief.targetCountries.join(', ')], ['Start', shortDate(brief.startDate)], ['Languages', brief.languages.join(', ')]],
    peek: ['Channel test', brief.actions.marketing],
  }
  return { tiles: [['Channels', '0'], ['Scheduled', '0'], ['Results', '—']], peek: ['Nothing planned yet', 'it starts from the brief'] }
}
