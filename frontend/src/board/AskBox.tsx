import { useRef, useState, type FormEvent } from 'react'
import { ArrowRight, Paperclip } from 'lucide-react'

export interface Release {
  title: string
  url: string | null
  file: File | null
  /** Object URL локального файлу для плеєра; живе лише в цій сесії. */
  audioUrl: string | null
}

const MAX = 20 * 1024 * 1024

// Клієнтська перевірка лише для швидкої підказки; фактичний формат/тривалість перевіряє backend при upload.
function fromFile(f: File): Release | string {
  if (!/\.(wav|mp3)$/i.test(f.name)) return 'A WAV or MP3 file is required.'
  if (f.size > MAX) return 'The file is larger than 20 MiB.'
  return { title: f.name.replace(/\.[^.]+$/, ''), url: null, file: f, audioUrl: URL.createObjectURL(f) }
}

function fromUrl(text: string): Release | string {
  let u: URL
  try {
    u = new URL(text)
  } catch {
    return 'Paste an HTTP/HTTPS link or attach a file.'
  }
  if (!/^https?:$/.test(u.protocol) || text.length > 2000) return 'The link must be HTTP/HTTPS, up to 2000 characters.'
  const last = decodeURIComponent(u.pathname.split('/').filter(Boolean).pop() ?? '')
  return { title: last.replace(/\.[^.]+$/, '') || u.hostname, url: text, file: null, audioUrl: null }
}

/** Центральний блок дошки: спершу — лише поле треку; після — шапка релізу й поле уточнення брифу. */
export function AskBox({ release, onCreate, onBrief }: { release: Release | null; onCreate(r: Release): void; onBrief(text: string): void }) {
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  const fileInput = useRef<HTMLInputElement>(null)

  const take = (r: Release | string) => {
    if (typeof r === 'string') return setError(r)
    setError('')
    setText('')
    onCreate(r)
  }

  const submit = (e: FormEvent) => {
    e.preventDefault()
    const t = text.trim()
    if (!t) return
    if (!release) return take(fromUrl(t))
    setText('')
    onBrief(t)
  }

  return (
    <form className={`ask${release ? '' : ' intake'}`} onSubmit={submit}>
      {release ? (
        <div className="ask-head">
          <div className="cover" aria-hidden>
            <span className="disc" />
          </div>
          <div>
            <h1>{release.title}</h1>
            <p className="label">Artist not confirmed</p>
          </div>
        </div>
      ) : (
        <p className="label">New release · link or WAV/MP3 up to 20 MiB</p>
      )}
      {release?.audioUrl && <audio className="player" controls src={release.audioUrl} />}
      {release?.url && (
        <p className="muted small">
          Track URL (stored only): <a href={release.url} target="_blank" rel="noreferrer">{release.url}</a>
        </p>
      )}
      <div className="ask-row">
        {!release && (
          <>
            <input ref={fileInput} type="file" accept=".wav,.mp3,audio/wav,audio/mpeg" hidden onChange={(e) => e.target.files?.[0] && take(fromFile(e.target.files[0]))} />
            <button type="button" className="btn-ghost square" aria-label="Attach a WAV/MP3 file" onClick={() => fileInput.current?.click()}>
              <Paperclip size={18} />
            </button>
          </>
        )}
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={release ? 'Refine the brief: countries, languages, budget, #keywords…' : 'https://… track link'}
          aria-label={release ? 'Brief refinement' : 'Track link'}
          aria-invalid={!!error}
          autoFocus
        />
        <button type="submit" className="btn-primary square" aria-label={release ? 'Fill in the brief' : 'Add track'}>
          <ArrowRight size={18} />
        </button>
      </div>
      <p className="err" role="alert" aria-live="polite">
        {error}
      </p>
    </form>
  )
}
