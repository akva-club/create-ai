import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ChevronLeft, ChevronRight, ExternalLink, Heart, Play, X } from 'lucide-react'
import type { TrendVideo } from '../api/types'
import { compact, hue, shortDate } from '../common/format'
import { TikTokImage } from '../common/TikTokImage'
import tiktok from '../common/tiktok.svg'
import './trends.css'

const TIKTOK = 'https://www.tiktok.com'

/** Extract the creator from the validated post URL when the public handle was available. */
function author(video: TrendVideo): string {
  const name = new URL(video.url).pathname.split('/')[1]
  return name === '@' ? 'TikTok' : name
}

/** Load one official player at a time. Only its own window can report readiness or playback errors. */
function Player({ video }: { video: TrendVideo }): ReactNode {
  const frame = useRef<HTMLIFrameElement>(null)
  const [status, setStatus] = useState<'loading' | 'ready' | 'failed' | 'slow'>('loading')
  useEffect(() => {
    const timeout = window.setTimeout(() => setStatus('slow'), 12000)
    /** Autoplay can be blocked while manual playback is still available. */
    function receive(event: MessageEvent<unknown>): void {
      const data = event.data
      if (event.origin !== TIKTOK || event.source !== frame.current?.contentWindow ||
        !data || typeof data !== 'object' || !('x-tiktok-player' in data) || data['x-tiktok-player'] !== true || !('type' in data)) return
      if (data.type === 'onPlayerReady' || data.type === 'onStateChange') {
        window.clearTimeout(timeout)
        setStatus('ready')
      } else if (data.type === 'onPlayerError') {
        window.clearTimeout(timeout)
        const error = 'value' in data && data.value
        const autoplay = error && typeof error === 'object' && 'errorCode' in error && error.errorCode === 3002
        setStatus(autoplay ? 'ready' : 'failed')
      }
    }
    window.addEventListener('message', receive)
    return () => {
      window.clearTimeout(timeout)
      window.removeEventListener('message', receive)
    }
  }, [])

  return <div className="mk-player">
    {status === 'failed' ? <a className="mk-unavailable" href={video.url} target="_blank" rel="noreferrer">
      <TikTokImage url={video.coverUrl}><img src={tiktok} width="46" height="50" alt="" /></TikTokImage>
      <span role="status">This post cannot play here.</span>
      <strong>Open on TikTok <ExternalLink size={16} aria-hidden /></strong>
    </a> : <iframe ref={frame} title={`TikTok post by ${author(video)}`}
      src={`${TIKTOK}/player/v1/${video.providerVideoId}?autoplay=1&rel=0`}
      allow="autoplay; fullscreen; picture-in-picture" referrerPolicy="no-referrer" allowFullScreen />}
    {status === 'loading' && <span className="request-line" role="progressbar" aria-label="Loading TikTok player" />}
    {status === 'slow' && <p role="status">Still loading? Try opening this post on TikTok.</p>}
  </div>
}

/** Keep keyboard focus in the native dialog until it closes and unmounts the video. */
function Viewer({ videos, index, select }: {
  videos: TrendVideo[]
  index: number
  select(index: number | null): void
}): ReactNode {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => { dialog.current?.showModal() }, [])
  const video = videos[index]
  return <dialog ref={dialog} className="mk-viewer" aria-label="TikTok post"
    onClose={() => select(null)} onClick={event => { if (event.target === event.currentTarget) dialog.current?.close() }}
    onKeyDown={event => {
      if (event.key === 'ArrowLeft' && index > 0) select(index - 1)
      if (event.key === 'ArrowRight' && index < videos.length - 1) select(index + 1)
    }}>
    <div>
      <header>
        <img src={tiktok} width="19" height="21" alt="" />
        <strong>{author(video)}</strong>
        <button type="button" aria-label="Close player" onClick={() => dialog.current?.close()}><X size={20} /></button>
      </header>
      <Player key={video.providerVideoId} video={video} />
      {video.caption && <p dir="auto">{video.caption}</p>}
      <footer>
        <button type="button" aria-label="Previous post" disabled={!index} onClick={() => select(index - 1)}><ChevronLeft size={18} /></button>
        <span aria-live="polite">{index + 1} / {videos.length}</span>
        <button type="button" aria-label="Next post" disabled={index === videos.length - 1} onClick={() => select(index + 1)}><ChevronRight size={18} /></button>
        <a href={video.url} target="_blank" rel="noreferrer">Open on TikTok <ExternalLink size={14} /></a>
      </footer>
    </div>
  </dialog>
}

/** Render the saved sample as lazy cover images. No player is mounted before a click. */
export function TrendGrid({ videos }: { videos: TrendVideo[] }): ReactNode {
  const [index, select] = useState<number | null>(null)
  return <>
    <div className="mk-posts">
      {videos.map((video, position) => {
        const handle = author(video)
        const caption = video.caption.trim()
        return <button type="button" className="mk-post" key={video.providerVideoId}
          onClick={event => { event.currentTarget.focus({ preventScroll: true }); select(position) }} aria-haspopup="dialog"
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
        </button>
      })}
    </div>
    {index !== null && videos[index] && <Viewer videos={videos} index={index} select={select} />}
  </>
}
