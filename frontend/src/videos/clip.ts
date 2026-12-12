/** How a video fills the frame: whole picture with bars, or cropped to cover the frame. */
export type Fit = 'contain' | 'cover'

/** A piece of one source video, in that video's seconds. Segments play back to back in list order. */
export interface Segment {
  /** Id of the source video the piece comes from. */
  source: string
  start: number
  end: number
  fit: Fit
  /** Which part stays in view when `cover` crops, 0..1 across and down; 0.5 is the centre. */
  focusX: number
  focusY: number
}

/** Output frame size in pixels. */
export interface Format {
  width: number
  height: number
}

/** Text shown over the picture between two clip times. */
export interface TextItem {
  id: string
  /** Line breaks are kept; long lines wrap at 90% of the frame width. */
  text: string
  start: number
  end: number
  /** Centre of the text block, 0..1 of the frame width and height. */
  x: number
  y: number
  /** Font size as a share of the frame height. */
  size: number
  /** CSS colour, #rrggbb. */
  color: string
  /** Draw a dark box behind each line. */
  box: boolean
}

/** One music file placed on its own lane under the clip. */
export interface MusicClip {
  /** Id of the opened music file. */
  track: string
  /** Track second that plays at clip second 0; negative starts the track that many seconds into the clip. */
  audioStart: number
  /** Gain, 0..1. */
  volume: number
}

/** Non-destructive edit: pieces from any source videos in one frame format, their own sound, music lanes and text over them. */
export interface ClipEdit {
  format: Format
  /** Never empty. Pieces may come from the same source more than once. */
  segments: Segment[]
  /** Gain of the source videos' own sound, 0..1. */
  originalVolume: number
  music: MusicClip[]
  texts: TextItem[]
}

export const MIN_CLIP = 1
export const MIN_SEGMENT = 0.2
export const MIN_TEXT = 0.3

export const FORMATS: Record<string, Format> = {
  '9:16': { width: 1080, height: 1920 },
  '1:1': { width: 1080, height: 1080 },
  '4:5': { width: 1080, height: 1350 },
  '16:9': { width: 1920, height: 1080 },
}

const clamp = (v: number, lo: number, hi: number): number => Math.min(Math.max(v, lo), Math.max(lo, hi))

/** The preset whose shape is closest to a `width` × `height` video. */
export function nearestFormat(width: number, height: number): Format {
  const ratio = Math.log(width / height)
  return Object.values(FORMATS).reduce((best, f) => (Math.abs(Math.log(f.width / f.height) - ratio) < Math.abs(Math.log(best.width / best.height) - ratio) ? f : best))
}

/** A whole source video as a segment that shows the whole picture. */
export function segmentOf(source: string, duration: number): Segment {
  return { source, start: 0, end: duration, fit: 'contain', focusX: 0.5, focusY: 0.5 }
}

/** A fresh edit that keeps the whole of one video with its own sound, in the preset closest to its shape. */
export function initialEdit(source: string, duration: number, width: number, height: number): ClipEdit {
  return { format: nearestFormat(width, height), segments: [segmentOf(source, duration)], originalVolume: 1, music: [], texts: [] }
}

/** Where to draw a `sw` × `sh` picture in a `dw` × `dh` frame for `fit`, keeping the focus point in view when cropping. */
export function placement(sw: number, sh: number, dw: number, dh: number, fit: Fit, focusX: number, focusY: number): { x: number; y: number; w: number; h: number } {
  const scale = fit === 'cover' ? Math.max(dw / sw, dh / sh) : Math.min(dw / sw, dh / sh)
  const w = sw * scale
  const h = sh * scale
  // Same rule as CSS object-position percentages, so preview and export crop alike.
  return { x: (dw - w) * focusX, y: (dh - h) * focusY, w, h }
}

/** Texts on screen at clip time `t`, in list order (later ones draw on top). Blank texts never show. */
export function textsAt(edit: ClipEdit, t: number): TextItem[] {
  return edit.texts.filter((x) => x.text.trim() && t >= x.start && t < x.end)
}

/** Move text `id` to start at `start` (kept at 0 or later), keeping its length. */
export function moveText(edit: ClipEdit, id: string, start: number): ClipEdit {
  return { ...edit, texts: edit.texts.map((x) => (x.id === id ? { ...x, start: Math.max(start, 0), end: Math.max(start, 0) + x.end - x.start } : x)) }
}

/** Move one edge of text `id` to `t`, kept at 0 or later and at least MIN_TEXT from the other edge. */
export function textEdge(edit: ClipEdit, id: string, edge: 'start' | 'end', t: number): ClipEdit {
  return {
    ...edit,
    texts: edit.texts.map((x) => (x.id !== id ? x : edge === 'start' ? { ...x, start: clamp(t, 0, x.end - MIN_TEXT) } : { ...x, end: Math.max(t, x.start + MIN_TEXT) })),
  }
}

/** Insert `segment` so that it becomes segment `index`. */
export function insert(edit: ClipEdit, index: number, segment: Segment): ClipEdit {
  return { ...edit, segments: [...edit.segments.slice(0, index), segment, ...edit.segments.slice(index)] }
}

/** Move one edge of segment `index` to source time `t`, kept inside its source and at least MIN_SEGMENT from its other edge. */
export function moveEdge(edit: ClipEdit, index: number, edge: 'start' | 'end', t: number, sourceDuration: number): ClipEdit {
  const seg = edit.segments[index]
  const next = edge === 'start' ? { ...seg, start: clamp(t, 0, seg.end - MIN_SEGMENT) } : { ...seg, end: clamp(t, seg.start + MIN_SEGMENT, sourceDuration) }
  return { ...edit, segments: edit.segments.map((x, i) => (i === index ? next : x)) }
}

/** Put segment `from` at position `to`, shifting the ones between. */
export function move(edit: ClipEdit, from: number, to: number): ClipEdit {
  const segments = [...edit.segments]
  const [seg] = segments.splice(from, 1)
  segments.splice(clamp(to, 0, segments.length), 0, seg)
  return { ...edit, segments }
}

/** Drop segment `index`. Null when it is the last one left. */
export function remove(edit: ClipEdit, index: number): ClipEdit | null {
  return edit.segments.length > 1 ? { ...edit, segments: edit.segments.filter((_, i) => i !== index) } : null
}

/** Length of the clip: all segments back to back. */
export function clipLength(edit: ClipEdit): number {
  return edit.segments.reduce((sum, s) => sum + s.end - s.start, 0)
}

/** Clip time at which segment `index` starts. */
export function offsetOf(edit: ClipEdit, index: number): number {
  return clipLength({ ...edit, segments: edit.segments.slice(0, index) })
}

/** Segment index and source time that play at clip time `t`; past the end, the last frame of the last segment. */
export function locate(edit: ClipEdit, t: number): { index: number; time: number } {
  let at = 0
  for (const [index, s] of edit.segments.entries()) {
    const length = s.end - s.start
    if (t < at + length) return { index, time: s.start + Math.max(t - at, 0) }
    at += length
  }
  const last = edit.segments.length - 1
  return { index: last, time: edit.segments[last].end }
}

/** Cut the segment playing at clip time `t` into two. Null when `t` is too close to a segment edge or past the end. */
export function split(edit: ClipEdit, t: number): ClipEdit | null {
  if (t >= clipLength(edit)) return null
  const { index, time } = locate(edit, t)
  const seg = edit.segments[index]
  if (time - seg.start < MIN_SEGMENT || seg.end - time < MIN_SEGMENT) return null
  const segments = [...edit.segments]
  segments.splice(index, 1, { ...seg, end: time }, { ...seg, start: time })
  return { ...edit, segments }
}

/** Row of each item so that items overlapping in time sit on different rows; the first free row wins. */
export function stackRows(items: { start: number; end: number }[]): number[] {
  const rowEnds: number[] = []
  return items.map((x) => {
    let row = rowEnds.findIndex((end) => end <= x.start)
    if (row < 0) row = rowEnds.length
    rowEnds[row] = x.end
    return row
  })
}

/** Why the edit cannot be exported, or null. */
export function clipProblem(edit: ClipEdit): string | null {
  return clipLength(edit) < MIN_CLIP - 1e-6 ? `The clip must be at least ${MIN_CLIP} s long.` : null
}

/** Seconds as m:ss.s, for timeline readouts. Negative values get a leading minus. */
export function clock(s: number): string {
  const t = Math.round(Math.abs(s) * 10) / 10
  const m = Math.floor(t / 60)
  return `${s < 0 && t > 0 ? '−' : ''}${m}:${(t - m * 60).toFixed(1).padStart(4, '0')}`
}
