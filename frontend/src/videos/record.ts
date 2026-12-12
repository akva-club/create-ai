import { clipLength, locate, placement, textsAt, type ClipEdit } from './clip'
import { loadMedia, SegmentPlayer } from './player'
import { drawTexts } from './text'

/** Container this browser can record: MP4 where supported (Chrome 126+, Safari), WebM otherwise; '' when none. */
export function recordingType(): string {
  return ['video/mp4;codecs=avc1,mp4a.40.2', 'video/mp4', 'video/webm;codecs=vp9,opus', 'video/webm'].find((t) => MediaRecorder.isTypeSupported(t)) ?? ''
}

/**
 * Play the edit once on hidden media elements and record it: each segment's picture is drawn onto a canvas of the edit's
 * format with its own fit and focus, the texts on screen go on top in the `font` family, and the sound is the source
 * videos and every music lane mixed by their volumes.
 * Runs in real time and needs a visible tab, as timers slow in the background. Recording pauses while the player seeks
 * between segments. Reports progress 0..1. Rejects when the browser cannot load, capture or record the media.
 * shortcut: lossy real-time MediaRecorder re-encode in the browser; move export to server ffmpeg once generated videos come from the backend.
 */
export async function recordClip(
  sources: ReadonlyMap<string, string>,
  tracks: ReadonlyMap<string, string>,
  edit: ClipEdit,
  font: string,
  onProgress: (share: number) => void,
): Promise<Blob> {
  const type = recordingType()
  if (!type) throw new Error('This browser cannot record video; use Chrome or Edge.')
  const ctx = new AudioContext()
  const videos = new Map<string, HTMLVideoElement>()
  const streams: MediaStreamTrack[] = []
  const music = new Map<string, HTMLAudioElement>()
  let player: SegmentPlayer | null = null
  try {
    const out = ctx.createMediaStreamDestination()
    const mix = (el: HTMLMediaElement, gain: number) => {
      const g = ctx.createGain()
      g.gain.value = gain
      ctx.createMediaElementSource(el).connect(g).connect(out)
    }
    for (const id of new Set(edit.segments.map((s) => s.source))) {
      const url = sources.get(id)
      if (!url) throw new Error('A clip on the timeline has no video file.')
      const v = await loadMedia(document.createElement('video'), url)
      mix(v, edit.originalVolume)
      videos.set(id, v)
    }
    for (const lane of edit.music) {
      const url = tracks.get(lane.track)
      if (!url) throw new Error('A music lane has no audio file.')
      const a = await loadMedia(new Audio(), url)
      mix(a, lane.volume)
      music.set(lane.track, a)
    }
    await ctx.resume()

    const { width, height } = edit.format
    const canvas = Object.assign(document.createElement('canvas'), { width, height })
    const g = canvas.getContext('2d')!
    const draw = (t: number) => {
      const v = player?.active
      if (!v?.videoWidth) return
      const seg = edit.segments[locate(edit, t).index]
      const p = placement(v.videoWidth, v.videoHeight, width, height, seg.fit, seg.focusX, seg.focusY)
      g.fillStyle = '#000'
      g.fillRect(0, 0, width, height)
      g.drawImage(v, p.x, p.y, p.w, p.h)
      drawTexts(g, textsAt(edit, t), width, height, font)
    }
    streams.push(...canvas.captureStream(30).getVideoTracks(), ...out.stream.getAudioTracks())
    const recorder = new MediaRecorder(new MediaStream(streams), { mimeType: type })
    const chunks: Blob[] = []
    recorder.ondataavailable = (e) => chunks.push(e.data)
    const total = clipLength(edit)
    let finish = () => {}
    const ended = new Promise<void>((resolve) => (finish = resolve))
    const p = new SegmentPlayer((id) => videos.get(id), (id) => music.get(id), edit, {
      loop: false,
      onTime: (t) => {
        draw(t)
        onProgress(Math.min(t / total, 1))
      },
      onStall: (stalled) => {
        if (stalled) recorder.pause()
        else {
          draw(p.time)
          recorder.resume()
        }
      },
      onEnd: () => finish(),
    })
    player = p
    await p.seek(0)
    draw(0)
    recorder.start(1000)
    await p.play()
    await ended
    const stopped = new Promise<void>((resolve) => recorder.addEventListener('stop', () => resolve(), { once: true }))
    recorder.stop()
    await stopped
    return new Blob(chunks, { type: type.split(';')[0] })
  } finally {
    player?.pause()
    streams.forEach((t) => t.stop())
    videos.forEach((v) => v.pause())
    music.forEach((a) => a.pause())
    void ctx.close()
  }
}
