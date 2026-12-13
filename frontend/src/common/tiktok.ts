import type { TrendVideo } from '../api/types'

/** Require a canonical public link matching the player ID and safe preview fields. */
export function isTikTokPost(video: TrendVideo): boolean {
  return !!video && typeof video.caption === 'string'
    && typeof video.url === 'string' && /^https:\/\/www\.tiktok\.com\/@[\w.]*\/video\/\d+$/.test(video.url)
    && typeof video.providerVideoId === 'string' && video.url.split('/').pop() === video.providerVideoId
    && (video.coverUrl == null || (typeof video.coverUrl === 'string' && video.coverUrl.startsWith('https://')))
    && [video.likes, video.views].every(count => count === null || (typeof count === 'string' && /^\d+$/.test(count)))
}

/** Extract the creator from the validated post URL when the public handle was available. */
export function tikTokAuthor(video: TrendVideo): string {
  const name = new URL(video.url).pathname.split('/')[1]
  return name === '@' ? 'TikTok' : name
}

/** Preserve gallery order and include each valid post once, even when a search result repeats it. */
export function tikTokPlaylist(videos: readonly TrendVideo[]): TrendVideo[] {
  const posts = new Map(videos.filter(isTikTokPost).map(video => [video.providerVideoId, video]))
  return [...posts.values()]
}
