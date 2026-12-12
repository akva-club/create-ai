import { clipLength, locate, offsetOf, type ClipEdit } from './clip'

/** Load `src` into `el` and wait until its first frame or sample can play. Rejects on a media error. */
export function loadMedia<T extends HTMLMediaElement>(el: T, src: string): Promise<T> {
  el.preload = 'auto'
  el.src = src
  return new Promise((resolve, reject) => {
    el.addEventListener('loadeddata', () => resolve(el), { once: true })
    el.addEventListener('error', () => reject(new Error('The browser could not read this media file.')), { once: true })
  })
}

/** Seek `el` to `t` seconds and wait until the frame there is ready. */
function seekMedia(el: HTMLMediaElement, t: number): Promise<void> {
  if (Math.abs(el.currentTime - t) < 0.001 && el.readyState >= 2) return Promise.resolve()
  return new Promise((resolve) => {
    const go = () => {
      el.addEventListener('seeked', () => resolve(), { once: true })
      el.currentTime = t
    }
    // An element that has not read its metadata yet cannot seek.
    if (el.readyState === 0) el.addEventListener('loadedmetadata', go, { once: true })
    else go()
  })
}

export interface PlayerHooks {
  /** Wrap to the start at the end (preview) or stop and call `onEnd` (export). */
  loop: boolean
  /** Clip time, on every tick and after every seek. */
  onTime?(t: number): void
  /** True before the player seeks between segments, false once the next one plays; an exporter pauses recording meanwhile. */
  onStall?(stalled: boolean): void
  onEnd?(): void
}

const TICK_MS = 20
const DRIFT = 0.15

/**
 * Plays a ClipEdit across several source video elements, one per source, and keeps every music lane's element in step
 * with clip time. It never changes volumes or visibility: the caller shows `active` and mixes sound.
 * Runs on an interval, which a browser slows in a background tab, so playback must stay in a visible tab.
 */
export class SegmentPlayer {
  edit: ClipEdit
  playing = false
  private index = 0
  private timer = 0
  private busy = false

  /** `video` returns the element of a source id, `music` that of a music track id. Both are read on every use. */
  constructor(
    private readonly video: (source: string) => HTMLVideoElement | undefined,
    private readonly music: (track: string) => HTMLAudioElement | undefined,
    edit: ClipEdit,
    private readonly hooks: PlayerHooks,
  ) {
    this.edit = edit
  }

  /** Element of the segment at the playhead. */
  get active(): HTMLVideoElement | undefined {
    const seg = this.edit.segments[Math.min(this.index, this.edit.segments.length - 1)]
    return seg && this.video(seg.source)
  }

  /** Current clip time. */
  get time(): number {
    const i = Math.min(this.index, this.edit.segments.length - 1)
    const seg = this.edit.segments[i]
    const v = this.video(seg.source)
    return offsetOf(this.edit, i) + Math.min(Math.max((v?.currentTime ?? seg.start) - seg.start, 0), seg.end - seg.start)
  }

  /** Jump to clip time `t`; keeps playing if it was. */
  async seek(t: number): Promise<void> {
    const before = this.active
    const { index, time } = locate(this.edit, Math.min(Math.max(t, 0), clipLength(this.edit)))
    this.index = index
    const v = this.active
    if (before && before !== v) before.pause()
    if (!v) return
    await seekMedia(v, time)
    this.syncMusic(true)
    if (this.playing) await v.play()
    this.hooks.onTime?.(this.time)
  }

  /** Start playback from the playhead, or from the start when the playhead is at the end. */
  async play(): Promise<void> {
    if (this.playing) return
    this.playing = true
    if (this.time >= clipLength(this.edit) - 0.05) await this.seek(0)
    await this.active?.play()
    this.syncMusic(true)
    this.timer = window.setInterval(() => void this.tick(), TICK_MS)
  }

  pause(): void {
    this.playing = false
    clearInterval(this.timer)
    this.active?.pause()
    this.pauseMusic()
  }

  private pauseMusic(): void {
    for (const lane of this.edit.music) this.music(lane.track)?.pause()
  }

  /** Put each music lane where clip time says: play, hold or correct drift. `force` sets positions even when in step. */
  private syncMusic(force: boolean): void {
    const time = this.time
    for (const lane of this.edit.music) {
      const m = this.music(lane.track)
      if (!m) continue
      const want = lane.audioStart + time
      if (want < 0 || want >= m.duration) {
        m.pause()
        continue
      }
      if (force || Math.abs(m.currentTime - want) > DRIFT) m.currentTime = want
      if (this.playing && m.paused) void m.play()
      if (!this.playing) m.pause()
    }
  }

  /** Advance to the next segment at a segment end; music and time hooks otherwise. */
  private async tick(): Promise<void> {
    if (this.busy || !this.playing) return
    const segs = this.edit.segments
    this.index = Math.min(this.index, segs.length - 1)
    const v = this.active
    if (!v) return
    this.syncMusic(false)
    this.hooks.onTime?.(this.time)
    if (v.currentTime < segs[this.index].end - 0.01 && !v.ended) return
    this.busy = true
    this.hooks.onStall?.(true)
    v.pause()
    this.pauseMusic()
    if (this.index + 1 < segs.length) await this.seek(offsetOf(this.edit, this.index + 1))
    else if (this.hooks.loop) await this.seek(0)
    else {
      this.pause()
      this.busy = false
      this.hooks.onEnd?.()
      return
    }
    this.syncMusic(true)
    this.hooks.onStall?.(false)
    this.busy = false
  }
}
