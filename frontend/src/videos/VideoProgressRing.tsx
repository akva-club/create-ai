import { Check } from 'lucide-react'
import { openVideo, useClipWatcher, useVideoProgress } from './progress'

const RADIUS = 15
const CIRCUMFERENCE = 2 * Math.PI * RADIUS

/** A ring above the credits that fills as scene clips are made; its check stays until an MP4 is made. */
export default function VideoProgressRing() {
  useClipWatcher()
  const progress = useVideoProgress()
  if (!progress) return null
  const { done, total, finished } = progress
  const share = total ? done / total : 0
  const label = finished ? 'Clips ready: open the video and create the MP4' : `${done}/${total} clips generated`
  return (
    <button type="button" className={`vp-ring${finished ? ' vp-done' : ''}`} onClick={() => openVideo(progress.projectId)} aria-label={label} title={label}>
      <svg className="vp-svg" viewBox="0 0 36 36" aria-hidden>
        <circle className="vp-track" cx="18" cy="18" r={RADIUS} />
        <circle
          className="vp-fill"
          cx="18"
          cy="18"
          r={RADIUS}
          strokeDasharray={CIRCUMFERENCE}
          strokeDashoffset={CIRCUMFERENCE * (1 - (finished ? 1 : share))}
        />
      </svg>
      <span className="vp-center">{finished ? <Check size={14} /> : `${done}/${total}`}</span>
      <span className="vp-text" role="status">
        {finished ? 'Clips ready' : `${done}/${total} clips`}
      </span>
    </button>
  )
}
