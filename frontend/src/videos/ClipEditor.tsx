import { useEffect, useRef, useState, type DragEvent, type KeyboardEvent, type ReactNode } from 'react'
import {
  ArrowLeft, ArrowRight, Download, FilePlus2, Maximize2, Pause, Play, Redo2, Scissors, SkipBack, SkipForward,
  SquareSplitHorizontal, StepBack, StepForward, Trash2, Type, Undo2, Wand2, ZoomIn, ZoomOut,
} from 'lucide-react'
import { Button, ErrorText, Field, Loading, Section, Select } from '../common/ui'
import {
  clipLength, clipProblem, clock, FORMATS, initialEdit, insert, locate, MIN_TEXT, move, moveEdge, moveText, offsetOf,
  placement, remove, segmentOf, split, textEdge, type ClipEdit, type MusicClip, type Segment, type TextItem,
} from './clip'
import { DraftStore, type SourceFile, type TrackFile } from './draft'
import { loadMedia, SegmentPlayer } from './player'
import { recordClip } from './record'
import Stage from './Stage'
import { peaks, Thumbnailer } from './thumbs'
import Timeline, { thumbKey, type Selection } from './Timeline'

/** A video file opened from the computer, with a URL the page can play. */
type Source = SourceFile & { url: string }
/** A music file opened from the computer, with a URL the page can play. */
type Track = TrackFile & { url: string }
/** A template scene whose text can become a timed text. */
export interface Scene {
  startSecond: number
  endSecond: number
  text: string
}

const round = (t: number): number => Math.round(t * 10) / 10
const FRAME = 1 / 30
const HISTORY = 100
// Changes with the same gesture key this close together are one undo step, so a drag undoes in one go.
const GESTURE_MS = 800
const SAVE_MS = 400
const MEDIA = 'video/mp4,video/webm,video/quicktime,.wav,.mp3,audio/wav,audio/mpeg'
const ZOOM_MAX = 40
const TEXT_SECONDS = 3
const message = (e: unknown): string => (e instanceof Error ? e.message : String(e))

type Props = {
  /** Key of the saved draft in this browser; one per project. */
  draftKey: string
  /** Template scenes offered as ready-made texts. */
  scenes: Scene[]
  /** A rendered MP4 to open on the video track once, matched by file name. */
  video?: { name: string; url: string }
}

/**
 * Browser video editor: a preview in the chosen frame format with transport controls, an inspector for the selected
 * clip, text or music, and a timeline with text, video and music tracks. Undo/redo, keyboard shortcuts, file drop,
 * a draft kept in this browser, and in-browser export.
 */
export default function ClipEditor({ draftKey, scenes, video }: Props): ReactNode {
  const [sources, setSources] = useState<Source[]>([])
  const [tracks, setTracks] = useState<Track[]>([])
  const [edit, setEdit] = useState<ClipEdit | null>(null)
  const [past, setPast] = useState<ClipEdit[]>([])
  const [future, setFuture] = useState<ClipEdit[]>([])
  const [now, setNow] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [selection, setSelection] = useState<Selection>({ kind: 'segment', index: 0 })
  const [zoom, setZoom] = useState(1)
  const [thumbs, setThumbs] = useState<ReadonlyMap<string, string>>(new Map())
  const [dropping, setDropping] = useState(false)
  const [restoring, setRestoring] = useState(true)
  const [savedAt, setSavedAt] = useState<number | null>(null)
  const [progress, setProgress] = useState<number | null>(null)
  const [result, setResult] = useState<{ name: string; url: string } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const els = useRef(new Map<string, HTMLVideoElement>())
  const musicEls = useRef(new Map<string, HTMLAudioElement>())
  const textLayer = useRef<HTMLDivElement>(null)
  const player = useRef<SegmentPlayer | null>(null)
  const pendingSeek = useRef<number | null>(null)
  const gesture = useRef({ key: '', at: 0 })
  const thumbnailer = useRef<Thumbnailer | null>(null)
  const requested = useRef(new Set<string>())
  const store = useRef(new DraftStore(draftKey)).current
  // Files stored since the last saved draft, so New can delete them too.
  const unsaved = useRef<string[]>([])

  // shortcut: URLs of opened files live until the page unloads; revoking them on unmount breaks dev hot reload, which re-runs effects with state kept.
  const objectUrl = (blob: Blob): string => URL.createObjectURL(blob)
  useEffect(
    () => () => {
      player.current?.pause()
      thumbnailer.current?.dispose()
    },
    [],
  )

  /** Commit a new edit to state and the player; `seekTo` moves the playhead once the new elements are mounted. */
  const apply = (next: ClipEdit, seekTo?: number) => {
    setEdit(next)
    if (player.current) player.current.edit = next
    if (seekTo != null) pendingSeek.current = seekTo
  }
  /** Apply a user change as an undo step; a `gestureKey` merges a drag's many changes into one step. */
  const commit = (next: ClipEdit, seekTo?: number, gestureKey?: string) => {
    const at = Date.now()
    const g = gesture.current
    if (edit && !(gestureKey && gestureKey === g.key && at - g.at < GESTURE_MS)) setPast((p) => [...p.slice(1 - HISTORY), edit])
    gesture.current = { key: gestureKey ?? '', at }
    setFuture([])
    apply(next, seekTo)
  }
  /** Step back (`undo`) or forward through the history, keeping the playhead inside the restored clip. */
  const travel = (undo: boolean) => {
    const from = undo ? past : future
    const target = from.at(-1)
    if (!edit || !target || progress != null) return
    ;(undo ? setPast : setFuture)(from.slice(0, -1))
    ;(undo ? setFuture : setPast)((list) => [...list, edit])
    gesture.current = { key: '', at: 0 }
    apply(target, Math.min(now, clipLength(target)))
  }

  // Reopen the saved draft once.
  useEffect(() => {
    let alive = true
    store.load().then(
      (saved) => {
        if (!alive || !saved) return
        const url = (id: string) => objectUrl(saved.files.get(id)!)
        setSources(saved.draft.sources.map((s) => ({ ...s, url: url(s.id) })))
        setTracks(saved.draft.tracks.map((t) => ({ ...t, url: url(t.id) })))
        apply(saved.draft.edit, 0)
      },
      (e) => alive && setError(`Could not open the saved draft: ${message(e)}`),
    ).finally(() => alive && setRestoring(false))
    return () => void (alive = false)
  }, [store])

  // Selecting a render already on the timeline should jump to it without adding a duplicate.
  const imported = useRef<string | null>(null)
  useEffect((): void => {
    if (restoring || !video || imported.current === video.name) return
    const source = sources.find((s) => s.name === video.name)
    if (source && edit) {
      const index = edit.segments.findIndex((s) => s.source === source.id)
      if (index >= 0) {
        setSelection({ kind: 'segment', index })
        const time = offsetOf(edit, index)
        if (player.current) void player.current.seek(time)
        else pendingSeek.current = time
      }
      imported.current = video.name
      return
    }
    imported.current = video.name
    void run(async () => {
      const response = await fetch(video.url, { credentials: 'same-origin' })
      if (!response.ok) throw new Error(`Could not open the rendered video (${response.status}).`)
      await addFiles([new File([await response.blob()], video.name, { type: 'video/mp4' })])
    })
  }, [restoring, video, sources, edit])

  // Save the draft shortly after each change; a failed restore never overwrites it, because nothing is open then.
  useEffect(() => {
    if (restoring || !edit) return
    const timer = setTimeout(() => {
      const strip = <T extends { url: string }>({ url: _, ...file }: T) => file
      store.save({ edit, sources: sources.map(strip), tracks: tracks.map(strip) }).then(
        () => {
          unsaved.current = []
          setSavedAt(Date.now())
        },
        (e) => setError(`Could not save the draft in this browser: ${message(e)}`),
      )
    }, SAVE_MS)
    return () => clearTimeout(timer)
  }, [edit, sources, tracks, restoring])

  useEffect(() => {
    if (!edit) return
    player.current ??= new SegmentPlayer((id) => els.current.get(id), (id) => musicEls.current.get(id), edit, { loop: true, onTime: setNow })
    if (pendingSeek.current == null) return
    const t = pendingSeek.current
    pendingSeek.current = null
    void player.current.seek(t)
  }, [edit, sources])

  useEffect(() => {
    if (!edit) return
    els.current.forEach((v) => (v.volume = edit.originalVolume))
    for (const lane of edit.music) {
      const a = musicEls.current.get(lane.track)
      if (a) a.volume = lane.volume
    }
  }, [edit, sources])

  // Filmstrip: one frame per segment start, fetched once per source second.
  useEffect(() => {
    if (!edit) return
    thumbnailer.current ??= new Thumbnailer()
    for (const s of edit.segments) {
      const key = thumbKey(s)
      const url = sources.find((x) => x.id === s.source)?.url
      if (!url || requested.current.has(key)) continue
      requested.current.add(key)
      thumbnailer.current.frame(url, Math.round(s.start)).then(
        (img) => setThumbs((m) => new Map(m).set(key, img)),
        () => undefined, // A missing frame only leaves the segment plain.
      )
    }
  }, [edit, sources])

  const run = async (work: () => Promise<void>) => {
    setError(null)
    try {
      await work()
    } catch (e) {
      setError(message(e))
    }
  }

  /**
   * Add dropped or picked files: videos go on the video track after the selected clip (the first one starts a new
   * edit when none is open), audio files each get a music track. Each file is stored with the draft first. One undo
   * step for the whole batch.
   */
  const addFiles = (files: File[]) =>
    run(async () => {
      let next = edit
      let at = next ? Math.min(selected.index, next.segments.length - 1) + 1 : 0
      if (selected.kind !== 'segment' && next) at = locate(next, now).index + 1
      const newSources: Source[] = []
      const newTracks: Track[] = []
      for (const file of files) {
        const url = objectUrl(file)
        const id = crypto.randomUUID()
        if (file.type.startsWith('audio/') || /\.(wav|mp3)$/i.test(file.name)) {
          if (!next) throw new Error('Open a video first, then add music to it.')
          const a = await loadMedia(new Audio(), url)
          await store.putFile(id, file)
          unsaved.current.push(id)
          newTracks.push({ id, name: file.name, url, duration: a.duration, peaks: [] })
          next = { ...next, music: [...next.music, { track: id, audioStart: 0, volume: 1 }] }
          void peaks(file).then(
            (p) => setTracks((list) => list.map((t) => (t.id === id ? { ...t, peaks: p } : t))),
            () => undefined, // Without a waveform the track still plays.
          )
          continue
        }
        const v = await loadMedia(document.createElement('video'), url)
        if (!Number.isFinite(v.duration) || v.duration <= 0) throw new Error(`Could not read the length of ${file.name}.`)
        await store.putFile(id, file)
        unsaved.current.push(id)
        newSources.push({ id, name: file.name, url, duration: v.duration, width: v.videoWidth, height: v.videoHeight })
        next = next ? insert(next, at, segmentOf(id, v.duration)) : initialEdit(id, v.duration, v.videoWidth, v.videoHeight)
        at++
      }
      if (!next) return
      setSources((s) => [...s, ...newSources])
      setTracks((t) => [...t, ...newTracks])
      if (!edit) {
        setSelection({ kind: 'segment', index: 0 })
        setNow(0)
        apply(next, 0)
        return
      }
      if (newSources.length) setSelection({ kind: 'segment', index: at - 1 })
      commit(next, newSources.length ? offsetOf(next, at - newSources.length) : undefined)
    })

  /** Close the edit and delete its draft and stored files from this browser. */
  const reset = () =>
    run(async () => {
      await store.clear(unsaved.current)
      unsaved.current = []
      player.current?.pause()
      player.current = null
      setPlaying(false)
      setEdit(null)
      setSources([])
      setTracks([])
      setPast([])
      setFuture([])
      setResult(null)
      setSavedAt(null)
      setNow(0)
    })

  const onDragOver = (e: DragEvent<HTMLDivElement>) => {
    if (!e.dataTransfer.types.includes('Files')) return
    e.preventDefault()
    setDropping(true)
  }
  const onDrop = (e: DragEvent<HTMLDivElement>) => {
    setDropping(false)
    if (!e.dataTransfer.files.length) return
    e.preventDefault()
    void addFiles([...e.dataTransfer.files])
  }
  const dropProps = { onDragOver, onDragLeave: () => setDropping(false), onDrop }

  const valid = (s: Selection, e: ClipEdit): boolean => s.index < (s.kind === 'music' ? e.music : s.kind === 'text' ? e.texts : e.segments).length
  const selected: Selection = !edit || valid(selection, edit) ? selection : { kind: 'segment', index: locate(edit, now).index }

  if (restoring)
    return (
      <Section title="Clip editor" className="cr dr">
        <Loading label="Opening the saved draft" lines={4} />
      </Section>
    )

  if (!edit)
    return (
      <Section title="Clip editor" className="cr dr">
        <div className={`ve-drop${dropping ? ' ve-dropping' : ''}`} {...dropProps}>
          <FilePlus2 size={28} aria-hidden />
          <strong>Drop videos and music here</strong>
          <span className="cr-small">MP4 or WebM for the picture, WAV or MP3 for music. Generated videos will open here too. Your edit is kept in this browser.</span>
          <FileButton icon={null} multiple onPick={addFiles}>
            Choose files
          </FileButton>
          <ErrorText>{error}</ErrorText>
        </div>
      </Section>
    )

  const length = clipLength(edit)
  const first = sources.find((s) => s.id === edit.segments[0].source)!
  const problem = clipProblem(edit)
  const trackOf = (id: string) => tracks.find((t) => t.id === id)!
  const cut = split(edit, now)
  const busy = progress != null
  const formatKey = Object.entries(FORMATS).find(([, f]) => f.width === edit.format.width && f.height === edit.format.height)?.[0] ?? ''

  const seek = (t: number) => void player.current?.seek(Math.min(Math.max(t, 0), length))
  const toggle = async () => {
    const p = player.current
    if (!p || busy) return
    if (p.playing) p.pause()
    else await p.play()
    setPlaying(p.playing)
  }
  const splitHere = () => {
    if (!cut) return
    commit(cut)
    setSelection({ kind: 'segment', index: locate(cut, now).index })
  }
  const reorder = (from: number, to: number) => {
    if (from === to || to < 0 || to >= edit.segments.length) return
    const next = move(edit, from, to)
    const index = next.segments.indexOf(edit.segments[from])
    setSelection({ kind: 'segment', index })
    commit(next, offsetOf(next, index))
  }
  const deleteSelected = () => {
    const fallback: Selection = { kind: 'segment', index: locate(edit, now).index }
    if (selected.kind === 'music') {
      commit({ ...edit, music: edit.music.filter((_, i) => i !== selected.index) })
      setSelection(fallback)
      return
    }
    if (selected.kind === 'text') {
      commit({ ...edit, texts: edit.texts.filter((_, i) => i !== selected.index) })
      setSelection(fallback)
      return
    }
    const next = remove(edit, selected.index)
    if (!next) return
    const index = Math.min(selected.index, next.segments.length - 1)
    setSelection({ kind: 'segment', index })
    commit(next, offsetOf(next, index))
  }
  const trim = (index: number, edge: 'start' | 'end', t: number) => {
    const next = moveEdge(edit, index, edge, t, sources.find((s) => s.id === edit.segments[index].source)!.duration)
    const s = next.segments[index]
    // Show the last kept frame for an end edge; the frame at `end` itself is already cut.
    commit(next, offsetOf(next, index) + (edge === 'start' ? 0 : s.end - s.start - 0.05), `edge:${index}:${edge}`)
  }
  /** Change segment `index`; `gestureKey` as in commit. */
  const setSegment = (index: number, patch: Partial<Segment>, gestureKey?: string) =>
    commit({ ...edit, segments: edit.segments.map((s, i) => (i === index ? { ...s, ...patch } : s)) }, undefined, gestureKey)
  /** Change music lane `index`; `gestureKey` as in commit. */
  const setLane = (index: number, patch: Partial<MusicClip>, gestureKey?: string) =>
    commit({ ...edit, music: edit.music.map((m, i) => (i === index ? { ...m, ...patch } : m)) }, undefined, gestureKey)
  /** Change text `index`; `gestureKey` as in commit. */
  const setText = (index: number, patch: Partial<TextItem>, gestureKey?: string) =>
    commit({ ...edit, texts: edit.texts.map((x, i) => (i === index ? { ...x, ...patch } : x)) }, undefined, gestureKey)
  /** Add texts with default looks and select the first of them. */
  const addTexts = (items: Pick<TextItem, 'text' | 'start' | 'end'>[]) => {
    const made = items.map((i) => ({ id: crypto.randomUUID(), x: 0.5, y: 0.5, size: 0.06, color: '#ffffff', box: true, ...i }))
    commit({ ...edit, texts: [...edit.texts, ...made] })
    setSelection({ kind: 'text', index: edit.texts.length })
  }
  const newText = () => {
    const start = Math.max(Math.min(now, length - MIN_TEXT), 0)
    addTexts([{ text: 'Your text', start, end: Math.min(start + TEXT_SECONDS, Math.max(length, start + MIN_TEXT)) }])
  }

  /** Keep native fields and keys handled by the format picker out of editor shortcuts. */
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>): void => {
    if (e.defaultPrevented) return
    const t = e.target
    // Text fields keep their keys, including their own undo.
    if (t instanceof HTMLTextAreaElement || (t instanceof HTMLInputElement && t.type !== 'range')) return
    const key = e.key.toLowerCase()
    const mod = e.ctrlKey || e.metaKey
    const act: Record<string, () => void> = mod
      ? { z: () => travel(!e.shiftKey), y: () => travel(false) }
      : {
          ' ': () => void toggle(),
          s: splitHere,
          t: newText,
          delete: deleteSelected,
          backspace: deleteSelected,
          arrowleft: () => seek(now - (e.shiftKey ? 1 : FRAME)),
          arrowright: () => seek(now + (e.shiftKey ? 1 : FRAME)),
          home: () => seek(0),
          end: () => seek(length),
        }
    // Range inputs use arrows and Home/End themselves.
    if (t instanceof HTMLInputElement && !mod && key !== ' ' && key !== 's' && key !== 't') return
    const handler = act[key]
    if (!handler || busy) return
    e.preventDefault()
    handler()
  }

  const exportClip = async () => {
    if (problem || busy) return
    player.current?.pause()
    setPlaying(false)
    if (result) URL.revokeObjectURL(result.url)
    setResult(null)
    setProgress(0)
    await run(async () => {
      const font = getComputedStyle(textLayer.current!).fontFamily
      const blob = await recordClip(new Map(sources.map((s) => [s.id, s.url])), new Map(tracks.map((t) => [t.id, t.url])), edit, font, setProgress)
      const ext = blob.type === 'video/mp4' ? 'mp4' : 'webm'
      setResult({ name: `${first.name.replace(/\.[^.]+$/, '')}-edit.${ext}`, url: objectUrl(blob) })
    })
    setProgress(null)
  }

  const seg = selected.kind === 'segment' ? edit.segments[selected.index] : null
  const segSource = seg && sources.find((s) => s.id === seg.source)
  // Fill crops only the axis where the picture overflows the frame, so only that position slider does anything.
  const overflow = segSource && placement(segSource.width, segSource.height, edit.format.width, edit.format.height, 'cover', 0, 0)
  const cropAxis = !overflow ? null : overflow.w > edit.format.width + 1 ? 'x' : overflow.h > edit.format.height + 1 ? 'y' : null
  const lane = selected.kind === 'music' ? edit.music[selected.index] : null
  const text = selected.kind === 'text' ? edit.texts[selected.index] : null

  return (
    <section className="cr dr" aria-label="Clip editor">
      <header className="cr-run">
        <h2 className="dr-h">Clip editor</h2>
        {savedAt && <span className="cr-small">Draft saved in this browser</span>}
      </header>
      <div className={`ve${dropping ? ' ve-dropping' : ''}`} tabIndex={-1} onKeyDown={onKeyDown} {...dropProps}>
        <div className="ve-toolbar">
          <FileButton icon={<FilePlus2 size={14} />} multiple onPick={addFiles}>
            Add media
          </FileButton>
          <Button icon={<Undo2 size={14} />} disabled={!past.length || busy} onClick={() => travel(true)} title="Undo (Ctrl+Z)" aria-label="Undo" />
          <Button icon={<Redo2 size={14} />} disabled={!future.length || busy} onClick={() => travel(false)} title="Redo (Ctrl+Shift+Z)" aria-label="Redo" />
          <Select
            className="ve-format"
            aria-label="Frame format"
            value={formatKey}
            onChange={(k) => commit({ ...edit, format: FORMATS[k] })}
            options={Object.entries(FORMATS).map(([k, f]) => ({ value: k, label: `${k} · ${f.width}×${f.height}` }))}
          />
          <Button disabled={busy} onClick={() => window.confirm('Delete this edit and its files from this browser and start a new one? It cannot be undone.') && void reset()}>
            New
          </Button>
          <span className="ve-spacer" />
          <Button variant="primary" icon={<Scissors size={14} />} busy={busy && `Exporting… ${Math.round((progress ?? 0) * 100)}%`} disabled={!!problem} onClick={exportClip}>
            Export
          </Button>
        </div>
        {result && (
          <a className="btn-ghost cr-btn" href={result.url} download={result.name}>
            <Download size={14} /> {result.name}
          </a>
        )}
        {problem && <p className="pl-missing">{problem}</p>}
        <ErrorText>{error}</ErrorText>
        {busy && <p className="cr-small">Export plays the clip once in real time. Keep this tab open and in front.</p>}

        <div className="ve-main">
          <div className="ve-viewer">
            <Stage
              edit={edit}
              sources={sources}
              now={now}
              selectedText={text?.id ?? null}
              videoRef={(id, el) => {
                if (el) els.current.set(id, el)
                else els.current.delete(id)
              }}
              textLayer={textLayer}
              onToggle={() => void toggle()}
              onSelectText={(id) => setSelection({ kind: 'text', index: edit.texts.findIndex((x) => x.id === id) })}
              onMoveText={(id, x, y) => setText(edit.texts.findIndex((t) => t.id === id), { x, y }, `text-position:${id}`)}
            />
            <div className="ve-transport">
              <Button icon={<SkipBack size={15} />} onClick={() => seek(0)} aria-label="Go to start" title="Start (Home)" />
              <Button icon={<StepBack size={15} />} onClick={() => seek(now - FRAME)} aria-label="Previous frame" title="Previous frame (←)" />
              <Button variant="primary" className="ve-play" icon={playing ? <Pause size={18} /> : <Play size={18} />} onClick={toggle} disabled={busy} aria-label={playing ? 'Pause' : 'Play'} title="Play/pause (Space)" />
              <Button icon={<StepForward size={15} />} onClick={() => seek(now + FRAME)} aria-label="Next frame" title="Next frame (→)" />
              <Button icon={<SkipForward size={15} />} onClick={() => seek(length)} aria-label="Go to end" title="End (End)" />
              <span className="ve-time">
                {clock(now)} <span>/ {clock(length)}</span>
              </span>
            </div>
          </div>

          <aside className="ve-inspector" aria-label="Inspector">
            {seg && (
              <>
                <h3>Clip {selected.index + 1}</h3>
                <p className="cr-small ve-name">{sources.find((s) => s.id === seg.source)?.name}</p>
                <dl className="ve-facts">
                  <dt>In</dt>
                  <dd>{clock(seg.start)}</dd>
                  <dt>Out</dt>
                  <dd>{clock(seg.end)}</dd>
                  <dt>Length</dt>
                  <dd>{clock(seg.end - seg.start)}</dd>
                </dl>
                <fieldset className="vd-seg">
                  <legend>Frame</legend>
                  <label>
                    <input type="radio" name="clip-fit" checked={seg.fit === 'contain'} onChange={() => setSegment(selected.index, { fit: 'contain' })} /> Fit whole picture
                  </label>
                  <label>
                    <input type="radio" name="clip-fit" checked={seg.fit === 'cover'} onChange={() => setSegment(selected.index, { fit: 'cover' })} /> Fill frame
                  </label>
                </fieldset>
                {seg.fit === 'cover' && cropAxis === 'x' && (
                  <Field label="Picture position · left to right">
                    <input type="range" min={0} max={100} value={Math.round(seg.focusX * 100)} onChange={(e) => setSegment(selected.index, { focusX: Number(e.target.value) / 100 }, `focus-x:${selected.index}`)} />
                  </Field>
                )}
                {seg.fit === 'cover' && cropAxis === 'y' && (
                  <Field label="Picture position · top to bottom">
                    <input type="range" min={0} max={100} value={Math.round(seg.focusY * 100)} onChange={(e) => setSegment(selected.index, { focusY: Number(e.target.value) / 100 }, `focus-y:${selected.index}`)} />
                  </Field>
                )}
                {seg.fit === 'cover' && cropAxis === null && <p className="cr-small">This clip already matches the frame, nothing is cut off.</p>}
                <div className="ve-actions">
                  <Button icon={<ArrowLeft size={14} />} disabled={selected.index === 0} onClick={() => reorder(selected.index, selected.index - 1)}>
                    Earlier
                  </Button>
                  <Button icon={<ArrowRight size={14} />} disabled={selected.index === edit.segments.length - 1} onClick={() => reorder(selected.index, selected.index + 1)}>
                    Later
                  </Button>
                  <Button icon={<Trash2 size={14} />} disabled={edit.segments.length === 1} onClick={deleteSelected}>
                    Delete
                  </Button>
                </div>
                <Field label={`Video sound, all clips · ${Math.round(edit.originalVolume * 100)}%`}>
                  <input type="range" min={0} max={100} value={Math.round(edit.originalVolume * 100)} onChange={(e) => commit({ ...edit, originalVolume: Number(e.target.value) / 100 }, undefined, 'video-volume')} />
                </Field>
              </>
            )}
            {text && (
              <>
                <h3>Text {selected.index + 1}</h3>
                <Field label="Text">
                  <textarea rows={3} value={text.text} onChange={(e) => setText(selected.index, { text: e.target.value }, `text:${text.id}`)} />
                </Field>
                <dl className="ve-facts">
                  <dt>From</dt>
                  <dd>{clock(text.start)}</dd>
                  <dt>To</dt>
                  <dd>{clock(text.end)}</dd>
                </dl>
                <Field label={`Size · ${Math.round(text.size * 100)}% of the height`}>
                  <input type="range" min={2} max={15} step={0.5} value={text.size * 100} onChange={(e) => setText(selected.index, { size: Number(e.target.value) / 100 }, `text-size:${text.id}`)} />
                </Field>
                <div className="ve-actions">
                  <label className="ve-color">
                    <input type="color" value={text.color} onChange={(e) => setText(selected.index, { color: e.target.value }, `text-color:${text.id}`)} /> Colour
                  </label>
                  <label className="ve-check">
                    <input type="checkbox" checked={text.box} onChange={(e) => setText(selected.index, { box: e.target.checked })} /> Box behind
                  </label>
                  <Button onClick={() => setText(selected.index, { x: 0.5 })}>Centre</Button>
                </div>
                <p className="cr-small">Drag the text in the preview to move it, and its block on the timeline to retime it.</p>
                <div className="ve-actions">
                  <Button icon={<Trash2 size={14} />} onClick={deleteSelected}>
                    Delete text
                  </Button>
                </div>
              </>
            )}
            {lane && (
              <>
                <h3>Music</h3>
                <p className="cr-small ve-name">
                  {trackOf(lane.track).name} · {trackOf(lane.track).duration.toFixed(1)} s
                </p>
                <Field label={`Volume · ${Math.round(lane.volume * 100)}%`}>
                  <input type="range" min={0} max={100} value={Math.round(lane.volume * 100)} onChange={(e) => setLane(selected.index, { volume: Number(e.target.value) / 100 }, `music-volume:${lane.track}`)} />
                </Field>
                <Field label="Starts at, s of the clip">
                  {/* Committed on blur or Enter, so a half-typed "-" never reaches the edit; the key resets it after undo. */}
                  <input
                    key={`${lane.track}:${lane.audioStart}`}
                    type="number"
                    step={0.5}
                    defaultValue={-lane.audioStart}
                    onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
                    onBlur={(e) => {
                      const v = Number(e.target.value)
                      if (e.target.value.trim() && Number.isFinite(v) && -v !== lane.audioStart) setLane(selected.index, { audioStart: -v })
                      else e.target.value = String(-lane.audioStart)
                    }}
                  />
                </Field>
                <p className="cr-small">Negative skips the start of the track. You can also drag it on the timeline.</p>
                <div className="ve-actions">
                  <Button icon={<Trash2 size={14} />} onClick={deleteSelected}>
                    Delete music
                  </Button>
                </div>
              </>
            )}
            <p className="cr-small ve-keys">
              <kbd>Space</kbd> play · <kbd>S</kbd> split · <kbd>T</kbd> text · <kbd>Del</kbd> delete · <kbd>←</kbd>
              <kbd>→</kbd> frame · <kbd>Ctrl+Z</kbd> undo
            </p>
          </aside>
        </div>

        <div className="ve-timeline">
          <div className="ve-tltools">
            <Button icon={<SquareSplitHorizontal size={14} />} disabled={!cut} onClick={splitHere} title="Split at playhead (S)">
              Split
            </Button>
            <Button icon={<Type size={14} />} onClick={newText} title="Add text at playhead (T)">
              Add text
            </Button>
            {scenes.length > 0 && (
              <Button
                icon={<Wand2 size={14} />}
                onClick={() => addTexts(scenes.filter((s) => s.text.trim()).map((s) => ({ text: s.text, start: s.startSecond, end: s.endSecond })))}
                title="Add the selected template's scene texts at their times"
              >
                Template texts
              </Button>
            )}
            <Button icon={<Trash2 size={14} />} disabled={selected.kind === 'segment' && edit.segments.length === 1} onClick={deleteSelected} title="Delete selected (Del)">
              Delete
            </Button>
            <div className="ve-zoom" role="group" aria-label="Timeline scale">
              <Button icon={<ZoomOut size={14} />} disabled={zoom <= 1} onClick={(): void => setZoom((z) => Math.max(z / 1.5, 1))} aria-label="Zoom out" />
              <input type="range" min={0} max={100} value={Math.round((Math.log(zoom) / Math.log(ZOOM_MAX)) * 100)} onChange={(e): void => setZoom(ZOOM_MAX ** (Number(e.target.value) / 100))} aria-label="Timeline zoom" />
              <Button icon={<ZoomIn size={14} />} disabled={zoom >= ZOOM_MAX} onClick={(): void => setZoom((z) => Math.min(z * 1.5, ZOOM_MAX))} aria-label="Zoom in" />
              <Button icon={<Maximize2 size={14} />} onClick={(): void => setZoom(1)} aria-label="Fit the whole clip" title="Fit" />
            </div>
          </div>
          <Timeline
            edit={edit}
            names={new Map(sources.map((s) => [s.id, s.name]))}
            thumbs={thumbs}
            music={edit.music.map((m) => ({ lane: m, name: trackOf(m.track).name, duration: trackOf(m.track).duration, peaks: trackOf(m.track).peaks }))}
            now={now}
            selection={selected}
            zoom={zoom}
            onSeek={seek}
            onSelect={setSelection}
            onEdge={trim}
            onMove={reorder}
            onMusic={(i, start) => setLane(i, { audioStart: round(start) }, `music-position:${edit.music[i].track}`)}
            onTextMove={(i, start) => commit(moveText(edit, edit.texts[i].id, round(start)), undefined, `text-move:${edit.texts[i].id}`)}
            onTextEdge={(i, edge, t) => commit(textEdge(edit, edit.texts[i].id, edge, round(t)), undefined, `text-${edge}:${edit.texts[i].id}`)}
          />
        </div>
        {dropping && <div className="ve-dropmask">Drop to add videos and music</div>}
      </div>
      {edit.music.map((m) => (
        <audio
          key={m.track}
          ref={(el) => {
            if (el) musicEls.current.set(m.track, el)
            else musicEls.current.delete(m.track)
          }}
          src={trackOf(m.track).url}
          preload="auto"
        />
      ))}
    </section>
  )
}

function FileButton({ icon, multiple, onPick, children }: { icon: ReactNode; multiple?: boolean; onPick: (files: File[]) => void; children: ReactNode }) {
  return (
    <label className="btn-ghost cr-btn vd-file">
      {icon} {children}
      <input type="file" accept={MEDIA} multiple={multiple} onChange={(e) => (e.target.files?.length && onPick([...e.target.files]), (e.target.value = ''))} />
    </label>
  )
}
