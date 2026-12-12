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
const PLAN_DAYS = 7
const PLAN_SCRIPTS = 2

/** Creators: search count, the latest search result and shortlist fill. */
export function creators(p: Project | null, brief?: ReleaseBrief | BriefRevision | null): Summary {
  const last = p?.searches[0]
  const shortlist = p?.shortlist.length ?? 0
  if (!last && brief?.actions) return {
    tiles: [['Markets', brief.targetCountries.join(', ')], ['Languages', brief.languages.join(', ')], ['Shortlist', `${shortlist}/${SHORTLIST_MAX}`]],
    peek: ['Creator fit', brief.actions.creators],
  }
  return {
    tiles: [['Searches', String(p?.searches.length ?? 0)], ['Latest', last ? `${last.matches.length} found` : '—'], ['Shortlist', `${shortlist}/${SHORTLIST_MAX}`]],
    peek: !p?.brief && !brief ? ['No searches yet', 'a brief comes first'] : !last ? ['No searches yet', p ? 'run the first search' : 'discuss creator fit'] : [`“${last.query}”`, `${STATUS_LABEL[last.status] ?? last.status} · ${shortDate(last.createdAt)}`],
  }
}

/** Content plan: coverage of the latest generated campaign. */
export function plan(p: Project | null, brief?: ReleaseBrief | BriefRevision | null): Summary {
  const run = p?.campaigns[0]
  const result = run?.result
  const days = new Set(result?.planItems.map((i) => i.dayOffset)).size
  return {
    tiles: [['Days', `${days}/${PLAN_DAYS}`], ['Posts', String(result?.planItems.length ?? 0)], ['Scripts', `${result?.videoScripts.length ?? 0}/${PLAN_SCRIPTS}`]],
    peek: !run && brief?.actions && !p?.searches.length ? ['Proposed sequence', brief.actions.plan] : !run ? ['No content plan yet', !p?.brief && !brief ? 'missing: brief' : p?.searches.length ? 'ready to generate' : 'missing: creator search'] : [result ? 'Plan generated' : STATUS_LABEL[run.status] ?? run.status, shortDate(run.createdAt)],
  }
}

/** Budget: the brief budget against known creator rates. */
export function budget(p: Project | null, brief?: ReleaseBrief | BriefRevision | null): Summary {
  const b = p?.budget
  if (brief?.actions && (!b || !p?.shortlist.length || b.budgetMinor !== brief.budgetMinor)) return {
    tiles: [['Estimate', euro(brief.budgetMinor)], ['Reserve', `${brief.reserveBps / 100}%`], ['Currency', 'EUR']],
    peek: [euro(brief.budgetMinor), brief.actions.budget],
  }
  return {
    tiles: [[brief?.actions ? 'Estimate' : 'Budget', euro(b?.budgetMinor ?? null)], ['Remaining', euro(b?.remainingMinor ?? null)], ['Unknown rates', String(b?.unknownRates ?? 0)]],
    peek: !b ? ['Budget not set', 'it comes from the brief'] : b.withinKnownBudget ? ['Within budget', `reserve ${euro(b.reserveMinor)}`] : ['Over budget', `known costs ${euro(b.knownCostsMinor)}`],
  }
}

/** Video: research runs, templates and renders. */
export function video(p: Project | null, brief?: ReleaseBrief | BriefRevision | null): Summary {
  const research = p?.ideaResearchRuns.length ?? 0
  const templates = p?.videoTemplates.length ?? 0
  const render = p?.videoRenders[0]
  if (!render && !templates && !research && brief?.actions) return {
    tiles: [['Research', '0'], ['Templates', '0'], ['Renders', '0']],
    peek: ['Video concept', brief.actions.video],
  }
  return {
    tiles: [['Research', String(research)], ['Templates', String(templates)], ['Renders', String(p?.videoRenders.length ?? 0)]],
    peek: render ? [`Render ${STATUS_LABEL[render.status] ?? render.status}`, shortDate(render.createdAt)] : templates ? [`${templates} template${templates === 1 ? '' : 's'}`, 'no render yet'] : ['No template yet', research ? 'pick an idea' : 'start with idea research'],
  }
}

/** Show the proposed channel test and distinguish it from executed activity. */
export function marketing(_project?: Project | null, brief?: ReleaseBrief | BriefRevision | null): Summary {
  if (brief?.actions) return {
    tiles: [['Test markets', brief.targetCountries.join(', ')], ['Start', shortDate(brief.startDate)], ['Results', '—']],
    peek: ['Channel test', brief.actions.marketing],
  }
  return { tiles: [['Channels', '0'], ['Scheduled', '0'], ['Results', '—']], peek: ['Nothing planned yet', 'it starts from the brief'] }
}
