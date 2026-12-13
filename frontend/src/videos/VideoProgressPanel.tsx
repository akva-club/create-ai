import { ChevronRight, CircleAlert, CircleCheck, Clapperboard, Loader2 } from 'lucide-react'
import { useLayoutEffect, type ReactNode } from 'react'
import { active, type VideoProgress } from './progress'
import { useVideoActivity } from './VideoActivity'

/** One segment per real scene, with no simulated percentage while the template is being prepared. */
export function GenerationProgress({ row }: { row: VideoProgress }): ReactNode {
  const { status, done, total, title } = row
  const Icon = status === 'Completed' ? CircleCheck : status === 'Failed' ? CircleAlert : Clapperboard
  return <span className="vp-progress" data-status={status}>
    <span className="vp-heading">
      <Icon size={16} aria-hidden /> Video generation
    </span>
    <span className="vp-title" title={title}>{title}</span>
    <span className="vp-status" role="status">
      {active(row) && <Loader2 className="cr-spin" size={13} aria-hidden />}
      {row.delayed ? 'Reconnecting…' : status}
      {total > 0 && <span className="vp-count">{done}/{total} <span>scenes</span></span>}
    </span>
    {total ? <span className="vp-meter" role="progressbar" aria-label="Scenes ready"
      aria-valuenow={done} aria-valuemax={total} aria-valuetext={`${done} of ${total} scenes ready`}>
      {Array.from({ length: total }, (_, i) => <i key={i} data-ready={i < done || undefined} />)}
    </span> : <span className="request-line" role="progressbar" aria-label="Preparing video scenes" />}
  </span>
}

/** Keep generation reachable above the credits, including jobs from another release. */
export default function VideoProgressPanel({ onOpen }: { onOpen(): void }): ReactNode {
  const { rows, show, focus } = useVideoActivity()
  useLayoutEffect((): void => {
    if (focus) onOpen()
  }, [focus, onOpen])
  if (!rows.length) return null
  return <section className="vp-panel" aria-label="Video generation">
    {rows.map(row => <button type="button" className="vp-open" key={row.templateId ?? row.projectId}
      aria-label={`Open video · ${row.title} · ${row.status}${row.total ? ` · ${row.done} of ${row.total} scenes ready` : ''}`}
      onClick={(): void => show(row)}>
      <GenerationProgress row={row} />
      <ChevronRight className="vp-arrow" size={15} aria-hidden />
    </button>)}
  </section>
}
