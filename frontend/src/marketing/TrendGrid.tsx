import type { ReactNode } from 'react'
import { Heart, Play } from 'lucide-react'
import type { TrendVideo } from '../api/types'
import { compact, hue, shortDate } from '../common/format'
import { tikTokAuthor } from '../common/tiktok'
import { TikTokImage } from '../common/TikTokImage'
import { TikTokGallery, TikTokPlayButton } from '../common/TikTokViewer'
import tiktok from '../common/tiktok.svg'
import './trends.css'

/** Render the saved sample as lazy cover images. No player is mounted before a click. */
export function TrendGrid({ videos }: { videos: TrendVideo[] }): ReactNode {
  return <TikTokGallery videos={videos}>
    <div className="mk-posts">
      {videos.map(video => {
        const handle = tikTokAuthor(video)
        const caption = video.caption.trim()
        return <TikTokPlayButton className="mk-post" key={video.providerVideoId} video={video}
          aria-label={`Play ${handle} · ${caption || 'TikTok post'} · ${compact(video.views)} views · ${compact(video.likes)} likes`}>
          <span className="mk-cover">
            <TikTokImage url={video.coverUrl}>
              <span className="mk-no-cover" style={{ backgroundColor: `hsl(${hue(video.url)} 32% 24%)` }}>
                <img src={tiktok} alt="" width="24" height="26" />
                <span dir="auto">{caption || handle}</span>
              </span>
            </TikTokImage>
            <span className="mk-play"><Play size={16} fill="currentColor" aria-hidden /></span>
            <span className="mk-post-stats">
              <span><Play size={14} aria-hidden />{compact(video.views)}</span>
              <span><Heart size={14} aria-hidden />{compact(video.likes)}</span>
            </span>
          </span>
          <span className="mk-post-info"><strong>{handle}</strong>{video.publishedAt && <time dateTime={video.publishedAt}>{shortDate(video.publishedAt)}</time>}</span>
          {caption && <span dir="auto" className="mk-post-caption">{caption}</span>}
        </TikTokPlayButton>
      })}
    </div>
  </TikTokGallery>
}
