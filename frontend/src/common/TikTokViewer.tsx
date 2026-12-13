import { createContext, useContext, useEffect, useRef, useState, type ComponentProps, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { ChevronLeft, ChevronRight, ExternalLink, X } from 'lucide-react'
import type { TrendVideo } from '../api/types'
import { isTikTokPost, tikTokAuthor, tikTokPlaylist } from './tiktok'
import { TikTokImage } from './TikTokImage'
import tiktok from './tiktok.svg'
import './styles/tiktok.css'

const TIKTOK = 'https://www.tiktok.com'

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

  return <div className="tiktok-player">
    {status === 'failed' ? <a className="tiktok-unavailable" href={video.url} target="_blank" rel="noreferrer">
      <TikTokImage url={video.coverUrl}><img src={tiktok} width="46" height="50" alt="" /></TikTokImage>
      <span role="status">This post cannot play here.</span>
      <strong>Open on TikTok <ExternalLink size={16} aria-hidden /></strong>
    </a> : <iframe ref={frame} title={`TikTok post by ${tikTokAuthor(video)}`}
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
  return <dialog ref={dialog} className="tiktok-viewer" aria-label="TikTok post"
    onClose={() => select(null)} onClick={event => { if (event.target === event.currentTarget) dialog.current?.close() }}
    onKeyDown={event => {
      if (event.key === 'ArrowLeft' && index > 0) select(index - 1)
      if (event.key === 'ArrowRight' && index < videos.length - 1) select(index + 1)
    }}>
    <div>
      <header>
        <img src={tiktok} width="19" height="21" alt="" />
        <strong>{tikTokAuthor(video)}</strong>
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

const OpenPost = createContext<((id: string) => void) | null>(null)

/** Share one on-demand dialog across all buttons in a gallery, including collapsed posts. */
export function TikTokGallery({ videos, children }: { videos: readonly TrendVideo[]; children: ReactNode }): ReactNode {
  const [selected, select] = useState<string | null>(null)
  const posts = selected === null ? [] : tikTokPlaylist(videos)
  const index = posts.findIndex(post => post.providerVideoId === selected)
  return <OpenPost.Provider value={select}>
    {children}
    {index >= 0 && createPortal(
      <Viewer videos={posts} index={index} select={next => select(next === null ? null : posts[next].providerVideoId)} />,
      document.body
    )}
  </OpenPost.Provider>
}

type PlayProps = Pick<ComponentProps<'button'>, 'className' | 'title' | 'aria-label' | 'children'> & { video: TrendVideo }

/** Open the requested post by ID and give the dialog a focus target to restore on close. */
export function TikTokPlayButton({ video, ...props }: PlayProps): ReactNode {
  const openPost = useContext(OpenPost)
  if (!openPost) throw new Error('TikTokPlayButton requires a TikTokGallery.')
  return <button {...props} type="button" aria-haspopup="dialog" disabled={!isTikTokPost(video)}
    onClick={event => {
      event.currentTarget.focus({ preventScroll: true })
      openPost(video.providerVideoId)
    }} />
}
