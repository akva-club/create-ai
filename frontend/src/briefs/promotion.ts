import type { Promotion } from '../api/types'

export const PROMOTIONS: Record<Promotion, string> = {
  track: 'Song', blog: 'Blog', news: 'News', education: 'Tutorials', other: 'Something else',
}

/** Briefs created before format routing were all music campaigns. */
export function isMusic(brief?: { promotion?: Promotion } | null): boolean {
  return (brief?.promotion ?? 'track') === 'track'
}

/** Validate the server's subject before rendering its choices or continuing a signed draft. */
export function isPromotion(value: unknown): value is Promotion {
  return typeof value === 'string' && Object.hasOwn(PROMOTIONS, value)
}
