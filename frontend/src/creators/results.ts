import type { CreatorMatch, ExcludedCreator, SearchRun } from '../api/types'

/** Screen old saved searches too, without changing historical evidence or shortlists. */
export function creatorResults(run: SearchRun): { matches: CreatorMatch[]; excluded: ExcludedCreator[] } {
  const matches: CreatorMatch[] = []
  const excluded = [...run.excluded]
  for (const match of run.matches) {
    if (match.inactive || !match.videoProvenance) {
      const reason = match.inactive ? 'No dated posts in the last 30 days' : 'Recent videos unavailable'
      excluded.push({ handle: match.profile.handle, reasons: [reason] })
    } else matches.push(match)
  }
  return { matches, excluded }
}

/** Normalize pasted or typed topics and preserve their first displayed spelling. */
export function splitTopics(text: string): string[] {
  return text.split(',').map(t => t.trim().replace(/\s+/g, ' ')).filter(Boolean)
}
