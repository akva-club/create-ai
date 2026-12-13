import type { Project } from '../api/types'

export const LANGS = [
  ['uk', 'Ukrainian'],
  ['en', 'English'],
  ['ro', 'Romanian'],
] as const

/** Match the brief's first language by its code or name for both template entry points. */
export function templateLanguage(project: Project): string {
  const first = project.brief?.languages[0]?.toLowerCase()
  return LANGS.find(([code, label]) => code === first || label.toLowerCase() === first)?.[0] ?? 'en'
}
