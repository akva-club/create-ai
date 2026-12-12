import { useEffect, useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { ArrowRight, ChevronLeft, ChevronRight } from 'lucide-react'
import { BRIEF_QUESTIONS, EMPTY_BRIEF, countryName, advanceBrief, parseBrief, splitList, type BriefForm } from './briefForm'
import { load, save, type Msg } from '../sessions/persist'
import { getProjectApi } from '../api/client'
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

/** Slider over fixed steps (the value is an integer for the answer). */
function Slider({ label, stops, start, format, onPick }: { label: string; stops: number[]; start: number; format(v: number): string; onPick(a: string): void }) {
  const [i, setI] = useState(stops.indexOf(start))
  return (
    <div className="slider">
      <output>{format(stops[i])}</output>
      <input type="range" min={0} max={stops.length - 1} value={i} onChange={(e) => setI(+e.target.value)} aria-label={label} aria-valuetext={format(stops[i])} />
      <div className="slider-foot">
        <span className="label">{format(stops[0])}</span>
        <button type="button" className="btn-primary chip-send" onClick={() => onPick(String(stops[i]))}>
          Send
        </button>
        <span className="label">{format(stops[stops.length - 1])}</span>
      </div>
    </div>
  )
}

const langName = new Intl.DisplayNames(['en'], { type: 'language' })
const named = (codes: string[], name: (c: string) => string | undefined): [string, string][] => codes.map((c) => [c, name(c) ?? c])

// Popular options are hints for a quick answer; a custom option can always be typed in the field.
const PICKERS: Partial<Record<keyof BriefForm, (pick: (a: string) => void, field: { text: string; setText(t: string): void }) => ReactNode>> = {
  genre: (p) => <Chips options={['Pop', 'Hip-hop', 'Rap', 'Drill', 'R&B', 'Indie', 'Rock', 'Electronic', 'House', 'Techno', 'Phonk', 'Folk'].map((g) => [g, g])} onPick={p} />,
  languages: (p, f) => <Chips multi={f} options={named(['uk', 'en', 'pl', 'ro', 'de', 'es', 'fr', 'pt', 'it', 'tr'], (c) => langName.of(c))} icon={(c) => <Flag code={LANG_COUNTRY[c] ?? c.toUpperCase()} />} onPick={p} />,
  countries: (p, f) => <Chips multi={f} options={named(['UA', 'PL', 'RO', 'MD', 'DE', 'GB', 'US', 'FR', 'ES', 'IT', 'CZ', 'LT'], countryName)} icon={(c) => <Flag code={c} />} onPick={p} />,
  region: (p) => (
    <Chips options={[...['Eastern Europe', 'Western Europe', 'Central Europe', 'Baltics', 'Balkans', 'North America', 'Latin America', 'Worldwide'].map((r): [string, string] => [r, r]), ['skip', 'Skip']]} onPick={p} />
  ),
  budget: (p) => (
    <Slider label="Budget, EUR" stops={[0, 100, 250, 500, 1000, 2500, 5000, 10000, 25000, 50000, 100000, 250000, 500000, 1000000]} start={1000} format={(v) => eur.format(v).replace('.00', '')} onPick={p} />
  ),
  reserve: (p) => <Slider label="Reserve, %" stops={Array.from({ length: 21 }, (_, n) => n * 5)} start={10} format={(v) => `${v} %`} onPick={p} />,
  startDate: (p) => <Calendar onPick={p} />,
}


export default function Brief({ release, onDone }: { release: Release; onDone(): void }) {
  const [api] = useState(getProjectApi)
  const [title, setTitle] = useState(release.title)
  const [artist, setArtist] = useState(release.artist ?? release.artistHint ?? '')
  const [projectId, setProjectId] = useState(release.projectId ?? null)
  const [uploadId, setUploadId] = useState(release.uploadId ?? null)
  const [revision, setRevision] = useState<BriefRevision | null>(null)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState('')
  const [saved] = useState(() => load().brief)
  const [msgs, setMsgs] = useState<Msg[]>(saved?.msgs ?? [{ from: 'ai', text: BRIEF_QUESTIONS[0][1] }])
  const [form, setForm] = useState(saved?.form ?? EMPTY_BRIEF)
  const [step, setStep] = useState(saved?.step ?? 0)
  const [text, setText] = useState(saved?.text ?? '')
  const log = useRef<HTMLOListElement>(null)
  const input = step === BRIEF_QUESTIONS.length ? parseBrief(form).input : null
  const question = BRIEF_QUESTIONS[step]
  const picker = input || !question ? undefined : PICKERS[question[0]]

  const launch = useRef<DOMRect | null>(null)
  // The sent answer flies from the input into its bubble, then the log scrolls to it smoothly.
  useLayoutEffect(() => {
    const el = log.current
    const from = launch.current
    launch.current = null
    el?.scrollTo({ top: el.scrollHeight, behavior: from ? 'smooth' : 'auto' })
    const mine = el?.querySelectorAll<HTMLElement>('.msg.me')
    const li = mine?.[mine.length - 1]
    if (!from || !li || matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const to = li.getBoundingClientRect()
    const dy = from.top - to.top + (el!.scrollHeight - el!.clientHeight - el!.scrollTop)
    li.animate([{ transform: `translate(${from.left - to.left}px,${dy}px)`, opacity: 1 }, { transform: 'none', opacity: 1 }], { duration: 280, easing: EASE_UI })
  }, [msgs])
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
    if (!a || input) return
    launch.current = document.querySelector('.brief .ask-row input')?.getBoundingClientRect() ?? null

    const r = advanceBrief(form, step, a)
    setMsgs([...msgs, { from: 'me', text: a }, { from: 'ai', text: r.reply }])
    setForm(r.form)
    setStep(r.step)
    setText('')
  }

  return (
    <section className="brief" aria-label="Campaign brief">
      <ol className="chat-log" ref={log} aria-live="polite">
        {msgs.map((m, i) => (
          <li key={i} className={`msg ${m.from}`}>
            {m.text}
          </li>
        ))}
        {picker && (
          <li key={`pick-${step}`} className="msg ai pick">
            {picker(answer, { text, setText })}
          </li>
        )}
        {input && (
          <li className="msg ai">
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
        <button type="submit" className="btn-primary square" aria-label="Send" disabled={!!input}>
          <ArrowRight size={18} />
        </button>
      </form>
    </section>
  )
}
