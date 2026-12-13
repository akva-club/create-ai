import type { CampaignResult, Project, SearchRun, ShortlistItem } from '../api/types'

const completed = new Set(['LIVE', 'CACHED', 'MIXED', 'PARTIAL', 'EMPTY'])

interface PlanSource {
  search: SearchRun
  recipients: ShortlistItem[]
}

/** Offer only current searches that add references or a matching shortlisted creator. */
export function planSources(project: Project): PlanSource[] {
  const briefId = project.brief?.id
  if (!briefId) return []
  const sources: PlanSource[] = []
  for (const search of project.searches) {
    if (search.briefRevisionId !== briefId || !completed.has(search.status) || !search.provenance?.snapshotId) continue
    const recipients = project.shortlist.filter((item) => item.included && search.matches.some((match) => match.creatorId === item.creatorId))
    if (search.references.length || recipients.length) sources.push({ search, recipients })
  }
  return sources
}

/** Keep open days between posts when an older calendar has no saved schedule. */
export function planPeriod(result: CampaignResult): { first: string; length: number } | null {
  const { options, planItems } = result
  const anchor = planItems[0]
  if (!anchor && !options?.startDate) return null
  return {
    first: options?.startDate ?? planDate(anchor.date, -anchor.dayOffset),
    length: options?.days ?? Math.max(...planItems.map(item => item.dayOffset)) + 1,
  }
}

/** Treat a saved date as a calendar day, regardless of daylight saving transitions. */
export function planDate(start: string, offset: number): string {
  const date = new Date(`${start}T00:00:00Z`)
  date.setUTCDate(date.getUTCDate() + offset)
  return date.toISOString().slice(0, 10)
}

/** Mirror the weekly cadence to show the cost in production time before generating. */
export function postCount(days: number, weekly: number): number {
  return Math.floor(days / 7) * weekly + Math.ceil((days % 7) * weekly / 7)
}

/** Only completed research with validated ideas can be selected as inspiration. */
export function planResearch(project: Project): Project['ideaResearchRuns'] {
  return project.ideaResearchRuns.filter((run) => run.briefRevisionId === project.brief?.id
    && run.generationMode === 'OLLAMA' && run.status !== 'EMPTY'
    && (completed.has(run.status) || run.status === 'SAVED_DATA')
    && run.data?.llmOutputValidated && run.data.ideas.length > 0)
}
