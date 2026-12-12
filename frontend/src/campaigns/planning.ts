import type { Project, SearchRun, ShortlistItem } from '../api/types'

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
    const recipients = project.shortlist.filter((item) => search.matches.some((match) => match.creatorId === item.creatorId))
    if (search.references.length || recipients.length) sources.push({ search, recipients })
  }
  return sources
}
