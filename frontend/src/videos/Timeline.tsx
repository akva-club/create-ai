import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import { Film, Music, Type } from 'lucide-react'
import { clipLength, clock, offsetOf, stackRows, type ClipEdit, type MusicClip, type Segment } from './clip'

/** What the inspector and the Delete key act on. */
export type Selection = { kind: 'segment' | 'music' | 'text'; index: number }

/** A music lane with what the timeline draws for it. */
export interface MusicLane {
  lane: MusicClip
  name: string
  duration: number
  /** Loudness envelope over the whole track, 0..1; empty while decoding. */
  peaks: number[]
}

/** Filmstrip cache key of a segment: its source and start rounded to a second, so trimming reuses frames. */
export const thumbKey = (s: Segment): string => `${s.source}@${Math.round(s.start)}`

const STEPS = [0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300]

const round = (t: number): number => Math.round(t * 10) / 10

type Props = {
  edit: ClipEdit
  names: ReadonlyMap<string, string>
  thumbs: ReadonlyMap<string, string>
  music: MusicLane[]
  now: number
  selection: Selection
  /** Timeline width as a multiple of the visible width; 1 fits the whole clip. */
  zoom: number
  onSeek: (t: number) => void
  onSelect: (selection: Selection) => void
  onEdge: (index: number, edge: 'start' | 'end', t: number) => void
  onMove: (from: number, to: number) => void
  onMusic: (index: number, audioStart: number) => void
  /** Move text `index` to start at clip time `start`. */
  onTextMove: (index: number, start: number) => void
  onTextEdge: (index: number, edge: 'start' | 'end', t: number) => void
}

/**
 * Editor timeline: a ruler to scrub on, a text track (drag a text or its edges to retime it), a video track of segments
 * back to back (click to select and seek, drag sideways to reorder, drag or arrow-key the edge handles to trim) and one
 * track per music file (drag or arrow-key to slide it).
 * Follows the playhead when it leaves the visible part.
 */
export default function Timeline({ edit, names, thumbs, music, now, selection, zoom, onSeek, onSelect, onEdge, onMove, onMusic, onTextMove, onTextEdge }: Props) {
  const scroll = useRef<HTMLDivElement>(null)
  const inner = useRef<HTMLDivElement>(null)
  const drag = useRef<{ x: number; value: number; perPx: number } | null>(null)
  // Segment being dragged to a new place: its index, the pointer's start x, and the drop index once it has moved.
  const [reorder, setReorder] = useState<{ from: number; x: number; to: number | null } | null>(null)
  const total = clipLength(edit)
  const pct = (t: number) => `${(t / total) * 100}%`
  const at = (x: number) => {
    const r = inner.current!.getBoundingClientRect()
    return Math.min(Math.max((x - r.left) / r.width, 0), 1) * total
  }

  useEffect(() => {
    const s = scroll.current
    const i = inner.current
    if (!s || !i) return
    const x = (now / total) * i.getBoundingClientRect().width
    if (x < s.scrollLeft || x > s.scrollLeft + s.clientWidth - 24) s.scrollLeft = x - s.clientWidth * 0.2
  }, [now, total, zoom])

  const step = STEPS.find((s) => total / zoom / s <= 10) ?? STEPS[STEPS.length - 1]
  const ticks = Array.from({ length: Math.floor(total / step) + 1 }, (_, i) => i * step)

  /** Pointer and key handlers that change `value` in seconds; `sign` -1 when moving right lowers it. */
  const control = (value: number, set: (v: number) => void, select: () => void, sign = 1) => ({
    onMouseDown: (e: { preventDefault(): void }) => e.preventDefault(),
    onPointerDown: (e: PointerEvent<HTMLElement>) => {
      e.stopPropagation()
      select()
      e.currentTarget.setPointerCapture(e.pointerId)
      drag.current = { x: e.clientX, value, perPx: total / inner.current!.getBoundingClientRect().width }
    },
    onPointerMove: (e: PointerEvent<HTMLElement>) => {
      const d = drag.current
      if (d && e.currentTarget.hasPointerCapture(e.pointerId)) set(d.value + sign * (e.clientX - d.x) * d.perPx)
    },
    onPointerUp: () => (drag.current = null),
    onKeyDown: (e: KeyboardEvent<HTMLElement>) => {
      const s = e.shiftKey ? 1 : 0.1
      const delta = { ArrowLeft: -s, ArrowDown: -s, ArrowRight: s, ArrowUp: s }[e.key]
      if (delta == null) return
      e.preventDefault()
      e.stopPropagation()
      set(value + sign * delta)
    },
  })
  const scrub = {
    onPointerDown: (e: PointerEvent<HTMLElement>) => {
      e.currentTarget.setPointerCapture(e.pointerId)
      onSeek(at(e.clientX))
    },
    onPointerMove: (e: PointerEvent<HTMLElement>) => e.currentTarget.hasPointerCapture(e.pointerId) && onSeek(at(e.clientX)),
  }

  const rows = stackRows(edit.texts)
  const rowCount = Math.max(...rows, 0) + 1
  const offsets = edit.segments.map((_, i) => offsetOf(edit, i))
  /** Final index for segment `from` dropped at clip time `t`: after every other segment whose middle is left of `t`. */
  const dropIndex = (from: number, t: number) =>
    edit.segments.filter((s, j) => j !== from && offsets[j] + (s.end - s.start) / 2 < t).length
  /** Clip time of the gap the segment would land in, for the insertion line. */
  const dropLine = (from: number, to: number) => {
    const others = edit.segments.map((_, j) => j).filter((j) => j !== from)
    return to < others.length ? offsets[others[to]] : total
  }
  const segmentPointer = (i: number) => ({
    onPointerDown: (e: PointerEvent<HTMLElement>) => {
      e.stopPropagation()
      onSelect({ kind: 'segment', index: i })
      onSeek(at(e.clientX))
      e.currentTarget.setPointerCapture(e.pointerId)
      setReorder({ from: i, x: e.clientX, to: null })
    },
    onPointerMove: (e: PointerEvent<HTMLElement>) => {
      if (!reorder || !e.currentTarget.hasPointerCapture(e.pointerId)) return
      // A few pixels of slack keep a click a click.
      if (reorder.to == null && Math.abs(e.clientX - reorder.x) < 6) return
      setReorder({ ...reorder, to: dropIndex(reorder.from, at(e.clientX)) })
    },
    onPointerUp: () => {
      if (reorder?.to != null && reorder.to !== reorder.from) onMove(reorder.from, reorder.to)
      setReorder(null)
    },
    onPointerCancel: () => setReorder(null),
  })
  return (
    <div className="tl">
      <div className="tl-heads">
        <div className="tl-corner">{clock(now)}</div>
        <div className={`tl-head${edit.texts.length ? '' : ' tl-empty'}`}>
          <Type size={13} aria-hidden /> Text
        </div>
        <div className="tl-head">
          <Film size={13} aria-hidden /> Video
        </div>
        {music.map((m, i) => (
          <button key={m.lane.track} type="button" className="tl-head" aria-pressed={selection.kind === 'music' && selection.index === i} onClick={() => onSelect({ kind: 'music', index: i })}>
            <Music size={13} aria-hidden /> <span>{m.name}</span>
          </button>
        ))}
        {music.length === 0 && (
          <div className="tl-head tl-empty">
            <Music size={13} aria-hidden /> Music
          </div>
        )}
      </div>
      <div ref={scroll} className="tl-scroll">
        <div ref={inner} className="tl-inner" style={{ width: `${zoom * 100}%` }}>
          <div className="tl-ruler" {...scrub} aria-label="Timeline ruler, drag to scrub">
            {ticks.map((t) => (
              <span key={t} style={{ left: pct(t) }}>
                {step >= 1 ? clock(t).replace(/\.0$/, '') : clock(t)}
              </span>
            ))}
          </div>
          <div className="tl-track" aria-label="Text track" {...scrub}>
            {edit.texts.map((x, i) => {
              const select = () => onSelect({ kind: 'text', index: i })
              return (
                <span
                  key={x.id}
                  className="tl-textclip"
                  role="slider"
                  tabIndex={0}
                  aria-current={(selection.kind === 'text' && selection.index === i) || undefined}
                  aria-label={`Text ${i + 1} timing`}
                  aria-valuenow={round(x.start)}
                  aria-valuetext={`From ${clock(x.start)} to ${clock(x.end)}`}
                  style={{ left: pct(x.start), width: pct(x.end - x.start), top: `${(rows[i] / rowCount) * 100}%`, height: `${100 / rowCount}%` }}
                  {...control(x.start, (v) => onTextMove(i, v), select)}
                >
                  <span className="tl-label">{x.text.trim() || 'Empty text'}</span>
                  {(['start', 'end'] as const).map((edge) => (
                    <span key={edge} className={`tl-handle tl-${edge}`} data-time={clock(x[edge])} aria-hidden {...control(x[edge], (v) => onTextEdge(i, edge, v), select)} />
                  ))}
                </span>
              )
            })}
          </div>
          <div className="tl-track" aria-label="Video track" {...scrub}>
            {edit.segments.map((s, i) => {
              const thumb = thumbs.get(thumbKey(s))
              return (
                <div
                  // An index key: a source-time key would remount the segment mid-trim and drop the pointer capture.
                  key={i}
                  className="tl-seg"
                  aria-current={(selection.kind === 'segment' && selection.index === i) || undefined}
                  data-moving={(reorder?.to != null && reorder.from === i) || undefined}
                  style={{ left: pct(offsets[i]), width: pct(s.end - s.start), backgroundImage: thumb ? `url(${thumb})` : undefined }}
                  {...segmentPointer(i)}
                >
                  <span className="tl-label">
                    {i + 1} · {names.get(s.source)} · {clock(s.end - s.start)}
                  </span>
                </div>
              )
            })}
            {reorder?.to != null && <span className="tl-insert" style={{ left: pct(dropLine(reorder.from, reorder.to)) }} aria-hidden />}
            {/* Trim handles sit beside the segments, not inside them, so a drag on an edge never reaches the segment's reorder drag. */}
            {edit.segments.flatMap((s, i) =>
              (['start', 'end'] as const).map((edge) => (
                <span
                  key={`${i}-${edge}`}
                  className={`tl-trim tl-trim-${edge}`}
                  data-active={(selection.kind === 'segment' && selection.index === i) || undefined}
                  data-time={clock(s[edge])}
                  style={{ left: pct(offsets[i] + (edge === 'end' ? s.end - s.start : 0)) }}
                  role="slider"
                  tabIndex={0}
                  aria-label={`Clip ${i + 1} ${edge}`}
                  aria-valuenow={round(s[edge])}
                  aria-valuetext={clock(s[edge])}
                  title={`Drag to trim the ${edge === 'start' ? 'start' : 'end'} of clip ${i + 1}`}
                  {...control(s[edge], (v) => onEdge(i, edge, v), () => onSelect({ kind: 'segment', index: i }))}
                />
              )),
            )}
          </div>
          {music.map((m, i) => (
            <div key={m.lane.track} className="tl-track" aria-label={`Music track ${i + 1}`} {...scrub}>
              <span
                className="tl-music"
                role="slider"
                tabIndex={0}
                aria-current={(selection.kind === 'music' && selection.index === i) || undefined}
                aria-label={`${m.name} position in the clip`}
                aria-valuenow={round(-m.lane.audioStart)}
                aria-valuetext={`Starts at ${clock(-m.lane.audioStart)} of the clip`}
                style={{ left: pct(-m.lane.audioStart), width: pct(m.duration) }}
                {...control(m.lane.audioStart, (v) => onMusic(i, v), () => onSelect({ kind: 'music', index: i }), -1)}
              >
                {m.peaks.length > 0 && (
                  <svg viewBox={`0 0 ${m.peaks.length} 100`} preserveAspectRatio="none" aria-hidden>
                    <path d={m.peaks.map((p, x) => `M${x} ${50 - p * 46}h0.7v${p * 92 + 0.5}h-0.7z`).join('')} />
                  </svg>
                )}
                <span className="tl-label">{m.name}</span>
              </span>
            </div>
          ))}
          {music.length === 0 && <div className="tl-track tl-empty" {...scrub} />}
          <span className="tl-playhead" style={{ left: pct(now) }} aria-hidden />
        </div>
      </div>
    </div>
  )
}
