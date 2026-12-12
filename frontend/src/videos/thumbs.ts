import { loadMedia } from './player'

const THUMB_HEIGHT = 72

/**
 * Grabs JPEG frames from local videos for the timeline filmstrip. Keeps one hidden element per video and runs one
 * grab at a time, so dragging a trim handle queues frames instead of decoding in parallel.
 */
export class Thumbnailer {
  private readonly videos = new Map<string, Promise<HTMLVideoElement>>()
  private queue: Promise<unknown> = Promise.resolve()

  /** Data URL of the frame at `t` seconds of the video at `url`. Rejects when the browser cannot decode it. */
  frame(url: string, t: number): Promise<string> {
    const job = this.queue.then(async () => {
      if (!this.videos.has(url)) this.videos.set(url, loadMedia(Object.assign(document.createElement('video'), { muted: true }), url))
      const v = await this.videos.get(url)!
      const target = Math.min(t, Math.max(v.duration - 0.05, 0))
      if (Math.abs(v.currentTime - target) > 0.001)
        await new Promise<void>((resolve) => {
          v.addEventListener('seeked', () => resolve(), { once: true })
          v.currentTime = target
        })
      const canvas = Object.assign(document.createElement('canvas'), { height: THUMB_HEIGHT, width: Math.round((THUMB_HEIGHT * v.videoWidth) / v.videoHeight) })
      canvas.getContext('2d')!.drawImage(v, 0, 0, canvas.width, canvas.height)
      return canvas.toDataURL('image/jpeg', 0.6)
    })
    this.queue = job.catch(() => undefined)
    return job
  }

  /** Release the hidden elements. */
  dispose(): void {
    this.videos.forEach((p) => void p.then((v) => v.removeAttribute('src')))
    this.videos.clear()
  }
}

/** Loudness envelope of an audio file: `buckets` peak values in 0..1 for drawing a waveform. Rejects when it cannot be decoded. */
export async function peaks(file: Blob, buckets = 240): Promise<number[]> {
  const ctx = new AudioContext()
  try {
    const data = (await ctx.decodeAudioData(await file.arrayBuffer())).getChannelData(0)
    const size = Math.max(Math.floor(data.length / buckets), 1)
    const out: number[] = []
    for (let b = 0; b < buckets; b++) {
      let max = 0
      for (let i = b * size; i < Math.min((b + 1) * size, data.length); i++) max = Math.max(max, Math.abs(data[i]))
      out.push(max)
    }
    const top = Math.max(...out, 1e-6)
    return out.map((p) => p / top)
  } finally {
    void ctx.close()
  }
}
