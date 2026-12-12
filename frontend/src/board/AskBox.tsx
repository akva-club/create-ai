import { useEffect, useLayoutEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowRight, Pause, Paperclip, Play } from 'lucide-react'
import { parseMusicLink, readMeta, type Meta, type MusicLink } from '../lib/musicLink'
import Brief from '../features/Brief'
import { load, save } from '../lib/persist'
import { EASE_UI, ease3, finished } from './engine'

export interface Release {
  title: string
  url: string | null
  file: File | null
  /** Object URL локального файлу для плеєра; живе лише в цій сесії. */
  audioUrl: string | null
  /** З прев'ю саме цього URL: обкладинка, назва джерела й підказка артиста (не підтверджений артист). */
  cover: string | null
  source: string | null
  artistHint: string | null
}

const MAX = 20 * 1024 * 1024

// Клієнтська перевірка лише для швидкої підказки; фактичний формат/тривалість перевіряє backend при upload.
function fromFile(f: File): Release | string {
  if (!/\.(wav|mp3)$/i.test(f.name)) return 'A WAV or MP3 file is required.'
  if (f.size > MAX) return 'The file is larger than 20 MiB.'
  return { title: f.name.replace(/\.[^.]+$/, ''), url: null, file: f, audioUrl: URL.createObjectURL(f), cover: null, source: null, artistHint: null }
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
  return { title: last.replace(/\.[^.]+$/, '') || u.hostname, url: text, file: null, audioUrl: null, cover: null, source: null, artistHint: null }
}

/** Результат читання метаданих, прив'язаний до URL: відповідь для іншого URL просто не збігається. */
interface Fetched {
  url: string
  status: 'ready' | 'empty' | 'error'
  meta: Meta | null
  note: string
}

async function fetchMeta(link: MusicLink, url: string, signal: AbortSignal): Promise<Fetched> {
  // Повільне джерело (TikTok відповідає секундами) не тримає прев'ю в «Reading…» вічно.
  const r = await fetch(link.meta!.url, { signal: AbortSignal.any([signal, AbortSignal.timeout(8000)]) })
  if (!r.ok) return { url, status: 'error', meta: null, note: `${link.name} answered HTTP ${r.status}: the link may be private, removed or region-locked.` }
  const meta = readMeta(link.meta!.via, await r.json())
  if (!meta) return { url, status: 'empty', meta: null, note: `${link.name} returned no metadata for this link.` }
  return { url, status: 'ready', meta, note: `Metadata from ${link.name}.` }
}

/** Пояснення для джерел, де браузер бачить лише сам URL. */
function urlOnlyNote(link: MusicLink): string {
  if (link.source === 'unknown') return 'Not a recognised music source. The link will be stored as is.'
  if (link.source === 'file') return 'Direct audio file. Tags are not read in the browser; the title comes from the file name.'
  if (!link.id) return `${link.name} ${link.kind}: the target is only known after a redirect, metadata unavailable.`
  return `${link.name} does not share metadata with the browser. Showing what the link itself proves.`
}

/** Прев'ю музики під полем посилання: джерело — одразу з URL, метадані — після паузи у введенні. */
function LinkPreview({ link, url, fetched }: { link: MusicLink; url: string; fetched: Fetched | null }) {
  const [listen, setListen] = useState<string | null>(null)
  const [badCover, setBadCover] = useState<string | null>(null)
  const loading = !!link.meta && !fetched
  const meta = fetched?.meta ?? null
  const cover = meta?.cover && meta.cover !== badCover ? meta.cover : null
  const playable = link.source === 'file' || !!link.embed
  const open = listen === url
  const status = loading ? `Reading ${link.name} metadata…` : fetched ? fetched.note : urlOnlyNote(link)

  return (
    <section className={`link-card${loading ? ' loading' : ''}`} aria-label="Track preview" aria-busy={loading}>
      <div className="cover" aria-hidden>
        {cover ? <img src={cover} alt="" referrerPolicy="no-referrer" onError={() => setBadCover(cover)} /> : <span className="disc" />}
      </div>
      <div className="link-body">
        <div className="link-tags">
          <span className={`badge ${link.source === 'unknown' ? 'badge-muted' : 'badge-accent'}`}>{link.name}</span>
          <span className="badge badge-muted">{link.kind}</span>
          {link.id && link.source !== 'file' && <span className="label link-id">ID {link.id}</span>}
        </div>
        <h2>{meta?.title ?? (loading ? 'Reading…' : link.source === 'file' ? link.id!.replace(/\.[^.]+$/, '') : 'Title unavailable')}</h2>
        <p className="muted">{meta?.artist ?? (loading ? '\u00a0' : meta ? `Artist not provided by ${link.name}` : 'Artist unavailable')}</p>
      </div>
      {playable && (
        <button type="button" className="btn-ghost link-listen" aria-pressed={open} onClick={() => setListen(open ? null : url)}>
          {open ? <Pause size={14} /> : <Play size={14} />}
          {open ? 'Hide' : 'Listen'}
        </button>
      )}
      <p className="label link-status" role="status" aria-live="polite">
        {status}
      </p>
      {open &&
        (link.embed ? (
          <iframe
            src={link.embed.src}
            height={link.embed.height}
            title={`${link.name} player`}
            allow="autoplay; encrypted-media; fullscreen; picture-in-picture; clipboard-write"
            sandbox="allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox allow-presentation"
          />
        ) : (
          <audio controls autoPlay src={url} />
        ))}
    </section>
  )
}

/** Центральний блок дошки: спершу — лише поле треку; після — шапка релізу й бриф. */
export function AskBox({ release, onCreate, onBriefDone }: { release: Release | null; onCreate(r: Release): void; onBriefDone(): void }) {
  const [text, setText] = useState(() => load().text)
  const [error, setError] = useState('')
  const fileInput = useRef<HTMLInputElement>(null)
  /** Object URL файлу, прикріпленого знову після перезавантаження (File у localStorage не зберігається). */
  const [reattached, setReattached] = useState<string | null>(null)
  useEffect(() => save({ text }), [text])
  const [badCover, setBadCover] = useState<string | null>(null)
  const intake = useRef<HTMLFormElement>(null)
  const box = useRef<HTMLElement>(null)
  /** Екранні прямокутники стартового екрана в момент відправки (s — масштаб камери): з них морфиться блок релізу. */
  const from = useRef<{ s: number; card?: DOMRect; cover?: DOMRect; title?: DOMRect; artist?: DOMRect; input?: DOMRect; send?: DOMRect } | null>(null)
  /** Статична копія стартового екрана поза React: те, що не переїжджає в блок (скрепка, текст посилання, бейджі), гасне. */
  const ghost = useRef<HTMLElement | null>(null)
  const [fetched, setFetched] = useState<Fetched | null>(null)
  const url = text.trim()
  const link = release ? null : parseMusicLink(url)

  // Метадані — через 400 мс після останньої зміни; abort скасовує запит для попереднього URL.
  useEffect(() => {
    if (!link?.meta) return
    const ctrl = new AbortController()
    const t = setTimeout(() => {
      fetchMeta(link, url, ctrl.signal)
        .then((f) => !ctrl.signal.aborted && setFetched(f))
        .catch(() => !ctrl.signal.aborted && setFetched({ url, status: 'error', meta: null, note: `Could not reach ${link.name}. Showing what the link itself proves.` }))
    }, 400)
    return () => {
      clearTimeout(t)
      ctrl.abort()
    }
    // link виводиться з url, тож url — повний ключ ефекту.
  }, [url, release])
  const current = fetched?.url === url ? fetched : null

  const take = (r: Release | string) => {
    if (typeof r === 'string') return setError(r)
    setError('')
    setText('')
    const f = intake.current
    const rect = (sel: string) => f?.querySelector(sel)?.getBoundingClientRect()
    const input = rect('.ask-row input[aria-label]')
    if (f && input)
      from.current = {
        s: input.width / f.querySelector<HTMLElement>('.ask-row input[aria-label]')!.offsetWidth,
        card: rect('.link-card'),
        cover: rect('.link-card .cover'),
        title: rect('.link-card h2'),
        artist: rect('.link-body > .muted'),
        input,
        send: rect('.ask-row [type=submit]'),
      }
    if (f && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
      const g = f.cloneNode(true) as HTMLElement
      g.classList.add('ghost')
      g.inert = true
      g.setAttribute('aria-hidden', 'true')
      g.querySelectorAll('iframe, audio').forEach((x) => x.remove())
      g.querySelector<HTMLInputElement>('.ask-row input[aria-label]')!.value = f.querySelector<HTMLInputElement>('.ask-row input[aria-label]')!.value
      f.after(g)
      ghost.current = g
    }
    onCreate(r)
  }

  // Морф стартового екрана в блок релізу (FLIP): картка прев'ю розростається у фон блоку, її обкладинка й назва
  // їдуть у шапку, поле посилання — вниз у поле чату; розмова проявляється після посадки. Лише transform/opacity
  // (+ border-radius фону, щоб кут не спотворювався неоднорідним scale). Обидва заміри — при одній камері:
  // layout-ефект дитини йде раніше за ефект Board, що переставляє камеру.
  useLayoutEffect(() => {
    const el = box.current
    const f = from.current
    const g = ghost.current
    from.current = ghost.current = null
    if (!el || !f) return g?.remove()
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) {
      const a = el.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 200 })
      return () => a.cancel()
    }
    const D = 850
    const q = (sel: string) => el.querySelector<HTMLElement>(sel)
    const ui: KeyframeAnimationOptions = { duration: D, easing: EASE_UI }
    const shift = (E: DOMRect, S: DOMRect) => `translate(${(S.left - E.left) / f.s}px,${(S.top - E.top) / f.s}px)`
    /** Елемент стартує з прямокутника S: рівномірний scale k (текст не спотворюється) або окремі sx/sy. */
    const flip = (node: HTMLElement | null, S: DOMRect | undefined, k: (E: DOMRect) => [number, number], fade = false) => {
      if (!node || !S) return []
      const E = node.getBoundingClientRect()
      const [sx, sy] = k(E)
      const o = fade ? [{ opacity: 0 }, { opacity: 1 }] : [{}, {}]
      return [node.animate([{ transformOrigin: '0 0', transform: `${shift(E, S)} scale(${sx},${sy})`, ...o[0] }, { transformOrigin: '0 0', transform: 'none', ...o[1] }], ui)]
    }
    const byH = (S?: DOMRect) => (E: DOMRect): [number, number] => [S!.height / E.height, S!.height / E.height]
    const byW = (S?: DOMRect) => (E: DOMRect): [number, number] => [S!.width / E.width, S!.width / E.width]

    // Фон: з картки прев'ю (без неї — з поля) до блоку; радіус компенсуємо в семплах, бо scale неоднорідний.
    const bg = q('.ask-bg')!
    const E = bg.getBoundingClientRect()
    const S = f.card ?? f.input!
    const r0 = 10 // радіус і картки прев'ю, і поля
    const frames = Array.from({ length: 25 }, (_, n): Keyframe => {
      const p = ease3(n / 24)
      const [w, h] = [S.width + (E.width - S.width) * p, S.height + (E.height - S.height) * p]
      const [x, y] = [S.left + (E.left - S.left) * p, S.top + (E.top - S.top) * p]
      const [sx, sy, r] = [w / E.width, h / E.height, r0 + (14 - r0) * p]
      return { transformOrigin: '0 0', transform: `translate(${(x - E.left) / f.s}px,${(y - E.top) / f.s}px) scale(${sx},${sy})`, borderRadius: `${r / sx}px / ${r / sy}px` }
    })
    const late = (node: Element | null, delay: number): Animation[] =>
      node ? [node.animate([{ opacity: 0, transform: 'translateY(10px)' }, { opacity: 1, transform: 'none' }], { duration: 450, delay, easing: 'cubic-bezier(.2,.8,.2,1)', fill: 'backwards' })] : []
    const label = q('.ask-title .label')
    // Назва з прев'ю ≠ назві релізу (напр. «Title unavailable» → хост): стара гасне в привиді, нова проявляється в польоті.
    const oldTitle = g?.querySelector<HTMLElement>('.link-card h2')
    const retitle = !!oldTitle && oldTitle.textContent !== q('.ask-title h1')?.textContent
    if (retitle) oldTitle.style.visibility = 'visible'
    const anims = [
      ...(g ? [g.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 300, easing: 'ease-out', fill: 'forwards' })] : []),
      bg.animate(frames, { duration: D, easing: 'linear' }),
      ...flip(q('.ask-head .cover'), f.cover, byW(f.cover)),
      ...flip(q('.ask-title h1'), f.title, byH(f.title), retitle),
      // Рядок артиста з прев'ю → підпис джерела/артиста в шапці: зсув і поява; старий рядок гасне в привиді.
      ...(f.artist ? flip(label, f.artist, () => [1, 1], true) : late(label, D * 0.6)),
      ...flip(q('.brief .ask-row input'), f.input, (e) => [f.input!.width / e.width, f.input!.height / e.height]),
      ...flip(q('.brief .ask-row button'), f.send, () => [1, 1]),
      // Після посадки підпису: інакше він ще їде через цей рядок і тексти накладаються.
      ...late(q('.ask-url') ?? q('.player'), D * 0.85),
      ...late(q('.chat-head'), D * 0.85),
      ...late(q('.chat-log'), D * 0.95),
    ]
    // Без обкладинки/назви в прев'ю (файл) шапка просто проявляється.
    if (!f.cover) anims.push(...late(q('.ask-head .cover'), D * 0.5))
    if (!f.title) anims.push(...late(q('.ask-title h1'), D * 0.5))
    el.classList.add('morph')
    let live = true
    finished(anims).then(() => {
      g?.remove()
      if (live) el.classList.remove('morph')
    })
    return () => {
      live = false
      g?.remove()
      el.classList.remove('morph')
      anims.forEach((a) => a.cancel())
    }
  }, [release])

  const submit = (e: FormEvent) => {
    e.preventDefault()
    const t = text.trim()
    if (!t) return
    const r = fromUrl(t)
    // Метадані з прев'ю — лише якщо воно належить саме цьому URL.
    const meta = current?.meta
    if (typeof r !== 'string' && meta) Object.assign(r, { title: meta.title ?? r.title, cover: meta.cover, source: link?.name ?? null, artistHint: meta.artist })
    take(r)
  }
  const reattach = (f: File) => {
    const r = fromFile(f)
    if (typeof r === 'string') return setError(r)
    setError('')
    setReattached(r.audioUrl)
  }

  if (release) {
    const audio = release.audioUrl ?? reattached
    return (
      <section className="ask" aria-label="Release" ref={box}>
        <div className="ask-bg" aria-hidden />
        <div className="ask-head">
          <div className="cover" aria-hidden>
            {release.cover && release.cover !== badCover ? <img src={release.cover} alt="" referrerPolicy="no-referrer" onError={() => setBadCover(release.cover)} /> : <span className="disc" />}
          </div>
          <div className="ask-title">
            <h1 title={release.title}>{release.title}</h1>
            <p className="label">{[release.source, release.artistHint ? `${release.artistHint} · not confirmed` : 'Artist not confirmed'].filter(Boolean).join(' · ')}</p>
            {audio && <audio className="player" controls src={audio} />}
            {!release.url && !audio && (
              <p className="muted small ask-url">
                {error || 'The audio file is not kept after a reload.'}{' '}
                <input ref={fileInput} type="file" accept=".wav,.mp3,audio/wav,audio/mpeg" hidden onChange={(e) => e.target.files?.[0] && reattach(e.target.files[0])} />
                <button type="button" className="btn-ghost" onClick={() => fileInput.current?.click()}>
                  <Paperclip size={14} /> Attach it again
                </button>
              </p>
            )}
            {release.url && (
              <p className="muted small ask-url">
                Track URL (stored only): <a href={release.url} target="_blank" rel="noreferrer">{release.url}</a>
              </p>
            )}
          </div>
        </div>
        <Brief onDone={onBriefDone} />
      </section>
    )
  }

  return (
    <form className="ask intake" onSubmit={submit} ref={intake}>
      <h1 className="greet">Hi! What are we releasing?</h1>
      {/* Як вікно чат-бота: поле зверху, під ним скрепка зліва й відправка справа — все в одній рамці. */}
      <div className="ask-row">
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Paste a track link or attach WAV/MP3" aria-label="Track link" aria-invalid={!!error} autoFocus />
        <input ref={fileInput} type="file" accept=".wav,.mp3,audio/wav,audio/mpeg" hidden onChange={(e) => e.target.files?.[0] && take(fromFile(e.target.files[0]))} />
        <button type="button" className="btn-ghost square" aria-label="Attach a WAV/MP3 file up to 20 MiB" title="WAV/MP3 up to 20 MiB" onClick={() => fileInput.current?.click()}>
          <Paperclip size={18} />
        </button>
        <button type="submit" className="btn-primary square" aria-label="Add track">
          <ArrowRight size={18} />
        </button>
      </div>
      {link && <LinkPreview link={link} url={url} fetched={current} />}
      <p className="err" role="alert" aria-live="polite">
        {error}
      </p>
    </form>
  )
}
