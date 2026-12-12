import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type FormEvent, type ReactNode } from 'react'
import { ArrowUp, ChevronLeft, ChevronRight, Square } from 'lucide-react'
import { BRIEF_QUESTIONS, EMPTY_BRIEF, countryName, advanceBrief, parseBrief, splitList, type BriefForm } from './briefForm'
import { load, save, type Msg } from '../sessions/persist'
import { getApiClient } from '../api/client'
import type { BriefRevision } from '../api/types'
import type { Release } from '../board/AskBox'
import { EASE_UI } from '../board/engine'

const eur = new Intl.NumberFormat('en', { style: 'currency', currency: 'EUR' })
const monthName = new Intl.DateTimeFormat('en', { month: 'long', year: 'numeric' })
const fullDate = new Intl.DateTimeFormat('en', { dateStyle: 'full' })
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`

/** Month grid (weeks start on Monday) for the start date question; clicking a day answers YYYY-MM-DD. */
function Calendar({ onPick }: { onPick(date: string): void }) {
  const today = new Date()
  const [m, setM] = useState(() => new Date(today.getFullYear(), today.getMonth(), 1))
  const lead = (m.getDay() + 6) % 7
  const days = new Date(m.getFullYear(), m.getMonth() + 1, 0).getDate()
  const shift = (n: number) => setM(new Date(m.getFullYear(), m.getMonth() + n, 1))
  return (
    <div className="cal">
      <div className="cal-head">
        <button type="button" className="btn-ghost cal-nav" aria-label="Previous month" onClick={() => shift(-1)}>
          <ChevronLeft size={16} />
        </button>
        <strong aria-live="polite">{monthName.format(m)}</strong>
        <button type="button" className="btn-ghost cal-nav" aria-label="Next month" onClick={() => shift(1)}>
          <ChevronRight size={16} />
        </button>
      </div>
      <div className="cal-grid">
        {['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su'].map((w) => (
          <span key={w} className="cal-wd" aria-hidden>
            {w}
          </span>
        ))}
        {Array.from({ length: days }, (_, i) => {
          const d = new Date(m.getFullYear(), m.getMonth(), i + 1)
          return (
            <button
              key={i}
              type="button"
              className={`cal-day${iso(d) === iso(today) ? ' today' : ''}`}
              style={i ? undefined : { gridColumnStart: lead + 1 }}
              aria-label={fullDate.format(d)}
              onClick={() => onPick(iso(d))}
            >
              {i + 1}
            </button>
          )
        })}
      </div>
    </div>
  )
}

const stripes = (dir: 'h' | 'v', colors: string[]) =>
  colors.map((c, i) =>
    dir === 'h' ? <rect key={i} y={(20 / colors.length) * i} width={30} height={20 / colors.length} fill={c} /> : <rect key={i} x={(30 / colors.length) * i} width={30 / colors.length} height={20} fill={c} />,
  )

// Windows renders flag emoji as letters, so these are simplified SVGs (3:2) without coats of arms or stars. Keyed by country code.
const FLAGS: Record<string, ReactNode> = {
  UA: stripes('h', ['#0057b7', '#ffd700']),
  GB: (
    <svg viewBox="0 0 60 30" width={30} height={20} preserveAspectRatio="xMidYMid slice">
      <rect width={60} height={30} fill="#012169" />
      <path d="M0,0 L60,30 M60,0 L0,30" stroke="#fff" strokeWidth={6} />
      <path d="M0,0 L60,30 M60,0 L0,30" stroke="#c8102e" strokeWidth={2} />
      <path d="M30,0 v30 M0,15 h60" stroke="#fff" strokeWidth={10} />
      <path d="M30,0 v30 M0,15 h60" stroke="#c8102e" strokeWidth={6} />
    </svg>
  ),
  PL: stripes('h', ['#fff', '#dc143c']),
  RO: stripes('v', ['#002b7f', '#fcd116', '#ce1126']),
  MD: [...stripes('v', ['#0046ae', '#ffd200', '#cc092f']), <ellipse key="e" cx={15} cy={10} rx={2.5} ry={3.5} fill="#b07e45" />],
  DE: stripes('h', ['#000', '#dd0000', '#ffce00']),
  US: [
    ...stripes('h', Array.from({ length: 13 }, (_, i) => (i % 2 ? '#fff' : '#b22234'))),
    <rect key="c" width={12} height={(20 / 13) * 7} fill="#3c3b6e" />,
  ],
  ES: stripes('h', ['#aa151b', '#f1bf00', '#f1bf00', '#aa151b']),
  FR: stripes('v', ['#0055a4', '#fff', '#ef4135']),
  PT: [<rect key="g" width={12} height={20} fill="#006600" />, <rect key="r" x={12} width={18} height={20} fill="#ff0000" />, <circle key="c" cx={12} cy={10} r={4} fill="#ffcc00" />],
  IT: stripes('v', ['#009246', '#fff', '#ce2b37']),
  CZ: [...stripes('h', ['#fff', '#d7141a']), <polygon key="t" points="0,0 15,10 0,20" fill="#11457e" />],
  LT: stripes('h', ['#fdb913', '#006a44', '#c1272d']),
  TR: [
    <rect key="bg" width={30} height={20} fill="#e30a17" />,
    <circle key="a" cx={11} cy={10} r={5} fill="#fff" />,
    <circle key="b" cx={12.25} cy={10} r={4} fill="#e30a17" />,
    <polygon key="s" points="14.5,10 16.23,9.44 16.23,7.62 17.29,9.1 19.02,8.53 17.95,10 19.02,11.47 17.29,10.9 16.23,12.38 16.23,10.56" fill="#fff" />,
  ],
  LV: stripes('h', ['#9e3039', '#9e3039', '#fff', '#9e3039', '#9e3039']),
  EE: stripes('h', ['#0072ce', '#000', '#fff']),
  SK: stripes('h', ['#fff', '#0b4ea2', '#ee1c25']),
  HU: stripes('h', ['#ce2939', '#fff', '#477050']),
  BG: stripes('h', ['#fff', '#00966e', '#d62612']),
  AT: stripes('h', ['#ed2939', '#fff', '#ed2939']),
  NL: stripes('h', ['#ae1c28', '#fff', '#21468b']),
  BE: stripes('v', ['#000', '#fdda24', '#ef3340']),
  IE: stripes('v', ['#169b62', '#fff', '#ff883e']),
  CH: [<rect key="bg" width={30} height={20} fill="#da291c" />, <rect key="v" x={13} y={4} width={4} height={12} fill="#fff" />, <rect key="h" x={9} y={8} width={12} height={4} fill="#fff" />],
  RS: stripes('h', ['#c6363c', '#0c4076', '#fff']),
  HR: stripes('h', ['#ff0000', '#fff', '#171796']),
  SI: stripes('h', ['#fff', '#005da4', '#ed1c24']),
  GR: [
    ...stripes('h', Array.from({ length: 9 }, (_, i) => (i % 2 ? '#fff' : '#0d5eaf'))),
    <rect key="c" width={(20 / 9) * 5} height={(20 / 9) * 5} fill="#0d5eaf" />,
    <rect key="v" x={(20 / 9) * 2} width={20 / 9} height={(20 / 9) * 5} fill="#fff" />,
    <rect key="h" y={(20 / 9) * 2} width={(20 / 9) * 5} height={20 / 9} fill="#fff" />,
  ],
  CA: [
    <rect key="bg" width={30} height={20} fill="#fff" />,
    <rect key="l" width={7.5} height={20} fill="#d52b1e" />,
    <rect key="r" x={22.5} width={7.5} height={20} fill="#d52b1e" />,
    <polygon key="m" points="15,4 16.5,7.5 18.5,6.5 17.8,11 19.5,10.5 15,15 10.5,10.5 12.2,11 11.5,6.5 13.5,7.5" fill="#d52b1e" />,
  ],
  MX: stripes('v', ['#006847', '#fff', '#ce1126']),
  BR: [<rect key="bg" width={30} height={20} fill="#009c3b" />, <polygon key="d" points="15,2.5 27,10 15,17.5 3,10" fill="#ffdf00" />, <circle key="c" cx={15} cy={10} r={4.5} fill="#002776" />],
  AR: [...stripes('h', ['#74acdf', '#fff', '#74acdf']), <circle key="s" cx={15} cy={10} r={2} fill="#f6b40e" />],
  CO: stripes('h', ['#fcd116', '#fcd116', '#003893', '#ce1126']),
  CL: [<rect key="r" width={30} height={20} fill="#d52b1e" />, <rect key="w" width={30} height={10} fill="#fff" />, <rect key="c" width={10} height={10} fill="#0039a6" />],
}
/** A language's flag is the country where it is primary; it matches the language code except for these. */
const LANG_COUNTRY: Record<string, string> = { uk: 'UA', en: 'GB' }

const Flag = ({ code }: { code: string }) =>
  FLAGS[code] ? (
    <svg className="flag" viewBox="0 0 30 20" aria-hidden>
      {FLAGS[code]}
    </svg>
  ) : null

/** Option chips: a single choice answers at once; multiple (multi) are collected into the answer field as "a, b" and sent with the field button. */
function Chips({ options, multi, icon, onPick }: { options: [string, string][]; multi?: { text: string; setText(t: string): void }; icon?(v: string): ReactNode; onPick(a: string): void }) {
  const on = multi ? splitList(multi.text) : []
  const has = (v: string) => on.some((x) => x.toLowerCase() === v.toLowerCase())
  const toggle = (v: string) => multi!.setText((has(v) ? on.filter((x) => x.toLowerCase() !== v.toLowerCase()) : [...on, v]).join(', '))
  return (
    <div className="chips">
      {options.map(([v, label]) => (
        <button key={v} type="button" className="chip" aria-pressed={multi ? has(v) : undefined} onClick={() => (multi ? toggle(v) : onPick(v))}>
          {icon?.(v)}
          {label}
        </button>
      ))}
    </div>
  )
}

/** Slider over fixed steps: moving it writes the value (an integer) into the answer field, which sends it. */
function Slider({ label, stops, start, format, field }: { label: string; stops: number[]; start: number; format(v: number): string; field: { text: string; setText(t: string): void } }) {
  const typed = stops.indexOf(Number(field.text))
  const i = typed >= 0 ? typed : stops.indexOf(start)
  useEffect(() => {
    if (!field.text.trim()) field.setText(String(start))
  }, []) // prefill once when the question opens
  return (
    <div className="slider" style={{ '--fill': `${(i / (stops.length - 1)) * 100}%` } as CSSProperties}>
      <output>{format(stops[i])}</output>
      <input type="range" min={0} max={stops.length - 1} value={i} onChange={(e) => field.setText(String(stops[+e.target.value]))} aria-label={label} aria-valuetext={format(stops[i])} />
      <div className="slider-foot">
        <span className="label">{format(stops[0])}</span>
        <span className="label">{format(stops[stops.length - 1])}</span>
      </div>
    </div>
  )
}

const langName = new Intl.DisplayNames(['en'], { type: 'language' })
const named = (codes: string[], name: (c: string) => string | undefined): [string, string][] => codes.map((c) => [c, name(c) ?? c])

/** Country hints per region; the region is asked first so the country chips narrow to it. */
const REGION_COUNTRIES: Record<string, string[]> = {
  'Eastern Europe': ['UA', 'PL', 'RO', 'MD', 'CZ', 'SK', 'HU', 'BG', 'LT', 'LV', 'EE'],
  'Western Europe': ['GB', 'IE', 'FR', 'DE', 'NL', 'BE', 'ES', 'PT', 'IT', 'AT', 'CH'],
  'Central Europe': ['PL', 'CZ', 'SK', 'HU', 'DE', 'AT', 'CH', 'SI'],
  Baltics: ['LT', 'LV', 'EE'],
  Balkans: ['RS', 'HR', 'SI', 'BG', 'RO', 'GR'],
  'North America': ['US', 'CA', 'MX'],
  'Latin America': ['MX', 'BR', 'AR', 'CO', 'CL'],
}
const POPULAR_COUNTRIES = ['UA', 'PL', 'RO', 'MD', 'DE', 'GB', 'US', 'FR', 'ES', 'IT', 'CZ', 'LT']

// Popular options are hints for a quick answer; a custom option can always be typed in the field.
const PICKERS: Partial<Record<keyof BriefForm, (pick: (a: string) => void, field: { text: string; setText(t: string): void }, form: BriefForm) => ReactNode>> = {
  genre: (p) => <Chips options={['Pop', 'Hip-hop', 'Rap', 'Drill', 'R&B', 'Indie', 'Rock', 'Electronic', 'House', 'Techno', 'Phonk', 'Folk'].map((g) => [g, g])} onPick={p} />,
  languages: (p, f) => <Chips multi={f} options={named(['uk', 'en', 'pl', 'ro', 'de', 'es', 'fr', 'pt', 'it', 'tr'], (c) => langName.of(c))} icon={(c) => <Flag code={LANG_COUNTRY[c] ?? c.toUpperCase()} />} onPick={p} />,
  region: (p) => <Chips options={[...[...Object.keys(REGION_COUNTRIES), 'Worldwide'].map((r): [string, string] => [r, r]), ['skip', 'Skip']]} onPick={p} />,
  countries: (p, f, form) => <Chips multi={f} options={named(REGION_COUNTRIES[form.region] ?? POPULAR_COUNTRIES, countryName)} icon={(c) => <Flag code={c} />} onPick={p} />,
  budget: (_, f) => (
    <Slider label="Budget, EUR" stops={[0, 100, 250, 500, 1000, 2500, 5000, 10000, 25000, 50000, 100000, 250000, 500000, 1000000]} start={1000} format={(v) => eur.format(v).replace('.00', '')} field={f} />
  ),
  reserve: (_, f) => <Slider label="Reserve, %" stops={Array.from({ length: 21 }, (_, n) => n * 5)} start={10} format={(v) => `${v} %`} field={f} />,
  startDate: (p) => <Calendar onPick={p} />,
}


// Hover tooltip on a message: "Dec 12, 2026, 4:46 PM".
const SENT_AT = new Intl.DateTimeFormat('en-US', { dateStyle: 'medium', timeStyle: 'short' })

export default function Brief({ release, onDone }: { release: Release; onDone(): void }) {
  const [api] = useState(getApiClient)
  const [title, setTitle] = useState(release.title)
  const [artist, setArtist] = useState(release.artist ?? release.artistHint ?? '')
  const [projectId, setProjectId] = useState(release.projectId ?? null)
  const [uploadId, setUploadId] = useState(release.uploadId ?? null)
  const [revision, setRevision] = useState<BriefRevision | null>(null)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState('')
  const [saved] = useState(() => load().brief)
  const [msgs, setMsgs] = useState<Msg[]>(() => saved?.msgs ?? [{ from: 'ai', text: BRIEF_QUESTIONS[0][1], at: Date.now() }])
  const [form, setForm] = useState(saved?.form ?? EMPTY_BRIEF)
  const [step, setStep] = useState(saved?.step ?? 0)
  const [text, setText] = useState(saved?.text ?? '')
  // The reply is computed locally at once but shown after a short delay, with typing dots meanwhile.
  const [typing, setTyping] = useState(false)
  const typingTimer = useRef(0)
  const undo = useRef<{ msgs: Msg[]; form: BriefForm; step: number; text: string } | null>(null)
  useEffect(() => () => clearTimeout(typingTimer.current), [])
  const log = useRef<HTMLOListElement>(null)
  const input = step === BRIEF_QUESTIONS.length ? parseBrief(form).input : null
  const question = BRIEF_QUESTIONS[step]
  const picker = input || !question ? undefined : PICKERS[question[0]]

  const launch = useRef<DOMRect | null>(null)
  // What was on screen when the chat opened: it appears at once, without the bubble pop-in or a scroll animation.
  const [opened] = useState(() => msgs.length)
  const [openedStep] = useState(step)
  const settled = (now: boolean) => (now ? ' settled' : '')
  const first = useRef(true)
  // The sent answer flies from the input into its bubble, then the log scrolls to it smoothly.
  useLayoutEffect(() => {
    const el = log.current
    const from = launch.current
    launch.current = null
    el?.scrollTo({ top: el.scrollHeight, behavior: first.current ? 'auto' : from || !typing ? 'smooth' : 'auto' })
    first.current = false
    const mine = el?.querySelectorAll<HTMLElement>('.msg.me')
    const li = mine?.[mine.length - 1]
    if (!from || !li || matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const to = li.getBoundingClientRect()
    const dy = from.top - to.top + (el!.scrollHeight - el!.clientHeight - el!.scrollTop)
    li.animate([{ transform: `translate(${from.left - to.left}px,${dy}px)`, opacity: 1 }, { transform: 'none', opacity: 1 }], { duration: 280, easing: EASE_UI })
  }, [msgs, typing])
  useEffect(() => save({ brief: { msgs, form, step, text, revisionId: revision?.id ?? null } }), [msgs, form, step, text, revision])
  useEffect(() => {
    if (!release.projectId) return
    let active = true
    api.project(release.projectId).then((project) => {
      if (!active) return
      setTitle(project.title)
      setArtist(project.artist)
      if (project.brief && saved?.revisionId) {
        setRevision(project.brief)
        const brief = project.brief
        setForm({ freeText: brief.freeText, genre: brief.genre, keywords: brief.keywords.join(', '),
          languages: brief.languages.join(', '), countries: brief.targetCountries.join(', '),
          region: brief.targetRegion, budget: (brief.budgetMinor / 100).toFixed(2),
          reserve: (brief.reserveBps / 100).toFixed(2), startDate: brief.startDate })
        setStep(BRIEF_QUESTIONS.length)
      }
    }).catch((failure: unknown) => {
      if (active) setSaveError(failure instanceof Error ? failure.message : 'Project request failed.')
    })
    return () => { active = false }
  }, [api, release.projectId, saved])

  /** Persist source, project, and brief through real endpoints, retaining IDs across retries. */
  async function persistBrief(): Promise<void> {
    if (!input || !title.trim() || !artist.trim() || saving) return
    setSaving(true)
    setSaveError('')
    try {
      let id = projectId
      let audioId = uploadId
      if (!id) {
        if (!release.url && !audioId) {
          if (!release.file) throw new Error('Attach the original audio file before saving.')
          audioId = (await api.uploadAudio(release.file)).uploadId
          setUploadId(audioId)
          save({ release: { ...load().release!, uploadId: audioId } })
        }
        const project = await api.createProject({
          title: title.trim(), artist: artist.trim(), tags: [],
          sourceUrl: release.url, uploadId: release.url ? null : audioId,
        })
        id = project.id
        setProjectId(id)
        save({ release: { ...load().release!, title: project.title, artist: project.artist,
          projectId: id, uploadId: project.uploadId } })
      }
      const saved = await api.saveBrief(id, input)
      setRevision(saved)
      save({ brief: { msgs, form, step, text, revisionId: saved.id } })
      onDone()
    } catch (failure: unknown) {
      setSaveError(failure instanceof Error ? failure.message : 'The brief could not be saved.')
    } finally {
      setSaving(false)
    }
  }

  /** Reopen the guided fields without altering any saved server revision. */
  function editBrief(): void {
    setRevision(null)
    setSaveError('')
    setStep(0)
    setText(form.freeText)
  }

  const send = (e: FormEvent) => {
    e.preventDefault()
    answer(text.trim())
  }
  const answer = (a: string) => {
    if (!a || input || typing) return
    launch.current = document.querySelector('.brief .ask-row input')?.getBoundingClientRect() ?? null

    const r = advanceBrief(form, step, a)
    undo.current = { msgs, form, step, text: a }
    const at = Date.now()
    setMsgs([...msgs, { from: 'me', text: a, at }, { from: 'ai', text: r.reply, at }])
    setForm(r.form)
    setStep(r.step)
    setText('')
    setTyping(true)
    typingTimer.current = window.setTimeout(() => setTyping(false), 600 + Math.random() * 700)
  }
  // Stop while the reply is pending: the answer is taken back and returns to the input, as if it was never sent.
  const stop = () => {
    const u = undo.current
    clearTimeout(typingTimer.current)
    setTyping(false)
    if (!u) return
    setMsgs(u.msgs)
    setForm(u.form)
    setStep(u.step)
    setText(u.text)
  }
  const shown = typing ? msgs.slice(0, -1) : msgs

  return (
    <section className="brief" aria-label="Campaign brief">
      <ol className="chat-log" ref={log} aria-live="polite">
        {shown.map((m, i) => (
          <li key={i} className={`msg ${m.from}${settled(i < opened)}`} data-at={m.at === undefined ? undefined : SENT_AT.format(m.at)}>
            {m.text}
          </li>
        ))}
        {typing && (
          <li className="msg ai typing" role="status">
            Thinking<span /><span /><span />
          </li>
        )}
        {!typing && picker && (
          <li key={`pick-${step}`} className={`msg ai pick${settled(step === openedStep && msgs.length === opened)}`}>
            {picker(answer, { text, setText }, form)}
          </li>
        )}
        {!typing && input && (
          <li className={`msg ai${settled(step === openedStep && msgs.length === opened)}`}>
            <dl className="brief-sum">
              <dt>Genre</dt>
              <dd>{input.genre}</dd>
              <dt>Keywords</dt>
              <dd>{input.keywords.join(', ')}</dd>
              <dt>Languages</dt>
              <dd>
                {input.languages.map((c, i) => (
                  <span key={c}>
                    {i > 0 && ', '}
                    <Flag code={LANG_COUNTRY[c] ?? c.toUpperCase()} />
                    {c}
                  </span>
                ))}
              </dd>
              <dt>Countries</dt>
              <dd>
                {input.targetCountries.map((c, i) => (
                  <span key={c}>
                    {i > 0 && ', '}
                    <Flag code={c} />
                    {countryName(c)}
                  </span>
                ))}
              </dd>
              <dt>Region</dt>
              <dd>{input.targetRegion || '—'}</dd>
              <dt>Budget</dt>
              <dd>{eur.format(input.budgetMinor / 100)}</dd>
              <dt>Reserve</dt>
              <dd>{input.reserveBps / 100} %</dd>
              <dt>Start</dt>
              <dd>{input.startDate}</dd>
            </dl>
            <div className="brief-save">
            {revision ? <p className="label" role="status">Saved · revision {revision.version}</p> : <>
              <div className="brief-fields">
              <label>Track title<input maxLength={200} required value={title} onChange={(event) => setTitle(event.target.value)} disabled={!!projectId || saving} /></label>
              <label>Artist<input maxLength={200} required value={artist} onChange={(event) => setArtist(event.target.value)} disabled={!!projectId || saving} /></label>
              </div>
              <button type="button" className="btn-primary" disabled={saving || !title.trim() || !artist.trim()} onClick={persistBrief}>{saving ? 'Saving…' : 'Save brief'}</button>
            </>}
            <button type="button" className="btn-ghost" disabled={saving} onClick={editBrief}>Edit brief</button>
            </div>
            {saveError && <p className="err" role="alert">{saveError}</p>}
          </li>
        )}
      </ol>
      <form className="ask-row" onSubmit={send}>
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={input ? 'The brief is complete' : picker ? 'Pick above or type your own…' : 'Enter your answer…'}
          aria-label="Answer"
          disabled={!!input}
          autoFocus
        />
        {typing ? (
          <button type="button" className="btn-primary square" aria-label="Stop" onClick={stop}>
            <Square size={14} fill="currentColor" />
          </button>
        ) : (
          <button type="submit" className="btn-primary square" aria-label="Send" disabled={!!input}>
            <ArrowUp size={24} />
          </button>
        )}
      </form>
    </section>
  )
}
