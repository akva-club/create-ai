import { useRef, type CSSProperties, type PointerEvent, type Ref } from 'react'
import { locate, textsAt, type ClipEdit } from './clip'

type Props = {
  edit: ClipEdit
  sources: { id: string; url: string }[]
  now: number
  selectedText: string | null
  /** Receives each source's video element as it mounts and null as it unmounts. */
  videoRef: (id: string, el: HTMLVideoElement | null) => void
  /** The text layer, whose computed font family the export draws with. */
  textLayer: Ref<HTMLDivElement>
  onToggle: () => void
  onSelectText: (id: string) => void
  /** New centre of text `id`, 0..1 of the frame; called on every move of a drag. */
  onMoveText: (id: string, x: number, y: number) => void
}

const clamp01 = (v: number): number => Math.min(Math.max(v, 0), 1)

/**
 * Preview frame in the edit's format: one video element per source, the active one shown with its segment's fit and
 * focus, and the texts on screen at the playhead. Click the frame to play or pause; drag a text to move it.
 */
export default function Stage({ edit, sources, now, selectedText, videoRef, textLayer, onToggle, onSelectText, onMoveText }: Props) {
  const frame = useRef<HTMLDivElement>(null)
  const drag = useRef<{ x: number; y: number; px: number; py: number } | null>(null)
  const seg = edit.segments[locate(edit, now).index]

  const textDrag = (id: string, x: number, y: number) => ({
    onClick: (e: { stopPropagation(): void }) => e.stopPropagation(),
    onPointerDown: (e: PointerEvent<HTMLElement>) => {
      e.stopPropagation()
      onSelectText(id)
      e.currentTarget.setPointerCapture(e.pointerId)
      drag.current = { x, y, px: e.clientX, py: e.clientY }
    },
    onPointerMove: (e: PointerEvent<HTMLElement>) => {
      const d = drag.current
      if (!d || !e.currentTarget.hasPointerCapture(e.pointerId)) return
      const r = frame.current!.getBoundingClientRect()
      onMoveText(id, clamp01(d.x + (e.clientX - d.px) / r.width), clamp01(d.y + (e.clientY - d.py) / r.height))
    },
    onPointerUp: () => (drag.current = null),
  })

  return (
    <div ref={frame} className="ve-stage" style={{ aspectRatio: `${edit.format.width} / ${edit.format.height}`, '--ar': edit.format.width / edit.format.height } as CSSProperties} onClick={onToggle}>
      {sources.map((s) => (
        <video
          key={s.id}
          ref={(el) => {
            videoRef(s.id, el)
          }}
          src={s.url}
          preload="auto"
          playsInline
          className={s.id === seg.source ? 'on' : undefined}
          style={s.id === seg.source ? { objectFit: seg.fit, objectPosition: `${seg.focusX * 100}% ${seg.focusY * 100}%` } : undefined}
        />
      ))}
      <div ref={textLayer} className="ve-texts">
        {textsAt(edit, now).map((t) => (
          <div
            key={t.id}
            className="ve-text"
            aria-current={t.id === selectedText || undefined}
            style={{ left: `${t.x * 100}%`, top: `${t.y * 100}%`, fontSize: `${t.size * 100}cqh`, color: t.color }}
            {...textDrag(t.id, t.x, t.y)}
          >
            {t.text.split('\n').map((line, i) => (
              <div key={i}>
                <span className={t.box && line ? 've-box' : undefined}>{line || ' '}</span>
              </div>
            ))}
          </div>
        ))}
      </div>
    </div>
  )
}
