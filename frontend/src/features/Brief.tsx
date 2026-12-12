import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { ArrowRight, ChevronLeft, ChevronRight } from 'lucide-react'
import { BRIEF_QUESTIONS, EMPTY_BRIEF, countryName, mockBriefTurn, parseBrief, splitList, type BriefForm } from '../lib/brief'
import { load, save, type Msg } from '../lib/persist'
import { MockTag } from '../ui'

const eur = new Intl.NumberFormat('en', { style: 'currency', currency: 'EUR' })
const monthName = new Intl.DateTimeFormat('en', { month: 'long', year: 'numeric' })
const fullDate = new Intl.DateTimeFormat('en', { dateStyle: 'full' })
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`

/** Місяць-сітка (тиждень з понеділка) для питання про дату старту; клік по дню — відповідь YYYY-MM-DD. */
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

/** Варіанти-чипи: один вибір одразу відповідає; кілька (multi) — збираються в поле відповіді «a, b», відправка кнопкою поля. */
function Chips({ options, multi, onPick }: { options: [string, string][]; multi?: { text: string; setText(t: string): void }; onPick(a: string): void }) {
  const on = multi ? splitList(multi.text) : []
  const has = (v: string) => on.some((x) => x.toLowerCase() === v.toLowerCase())
  const toggle = (v: string) => multi!.setText((has(v) ? on.filter((x) => x.toLowerCase() !== v.toLowerCase()) : [...on, v]).join(', '))
  return (
    <div className="chips">
      {options.map(([v, label]) => (
        <button key={v} type="button" className="chip" aria-pressed={multi ? has(v) : undefined} onClick={() => (multi ? toggle(v) : onPick(v))}>
          {label}
        </button>
      ))}
    </div>
  )
}

/** Повзунок по фіксованих кроках (значення — ціле число для відповіді). */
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

// Популярні варіанти — підказки для швидкої відповіді; власний варіант завжди можна написати в полі.
const PICKERS: Partial<Record<keyof BriefForm, (pick: (a: string) => void, field: { text: string; setText(t: string): void }) => ReactNode>> = {
  genre: (p) => <Chips options={['Pop', 'Hip-hop', 'Rap', 'Drill', 'R&B', 'Indie', 'Rock', 'Electronic', 'House', 'Techno', 'Phonk', 'Folk'].map((g) => [g, g])} onPick={p} />,
  languages: (p, f) => <Chips multi={f} options={named(['uk', 'en', 'pl', 'ro', 'de', 'es', 'fr', 'pt', 'it', 'tr'], (c) => langName.of(c))} onPick={p} />,
  countries: (p, f) => <Chips multi={f} options={named(['UA', 'PL', 'RO', 'MD', 'DE', 'GB', 'US', 'FR', 'ES', 'IT', 'CZ', 'LT'], countryName)} onPick={p} />,
  region: (p) => (
    <Chips options={[...['Eastern Europe', 'Western Europe', 'Central Europe', 'Baltics', 'Balkans', 'North America', 'Latin America', 'Worldwide'].map((r): [string, string] => [r, r]), ['skip', 'Skip']]} onPick={p} />
  ),
  budget: (p) => (
    <Slider label="Budget, EUR" stops={[0, 100, 250, 500, 1000, 2500, 5000, 10000, 25000, 50000, 100000, 250000, 500000, 1000000]} start={1000} format={(v) => eur.format(v).replace('.00', '')} onPick={p} />
  ),
  reserve: (p) => <Slider label="Reserve, %" stops={Array.from({ length: 21 }, (_, n) => n * 5)} start={10} format={(v) => `${v} %`} onPick={p} />,
  startDate: (p) => <Calendar onPick={p} />,
}

/** Бриф релізу в центральному блоці: чат, де асистент питає поля BriefInput. Стан переживає перезавантаження (persist). */
export default function Brief({ onDone }: { onDone(): void }) {
  const [saved] = useState(() => load().brief)
  const [msgs, setMsgs] = useState<Msg[]>(saved?.msgs ?? [{ from: 'ai', text: BRIEF_QUESTIONS[0][1] }])
  const [form, setForm] = useState(saved?.form ?? EMPTY_BRIEF)
  const [step, setStep] = useState(saved?.step ?? 0)
  const [text, setText] = useState(saved?.text ?? '')
  const log = useRef<HTMLOListElement>(null)
  const input = step === BRIEF_QUESTIONS.length ? parseBrief(form).input : null
  const picker = input ? undefined : PICKERS[BRIEF_QUESTIONS[step][0]]

  useEffect(() => {
    log.current?.scrollTo({ top: log.current.scrollHeight })
  }, [msgs])
  useEffect(() => save({ brief: { msgs, form, step, text } }), [msgs, form, step, text])

  const send = (e: FormEvent) => {
    e.preventDefault()
    answer(text.trim())
  }
  const answer = (a: string) => {
    if (!a || input) return
    // Тут буде запит до ІІ бекенду; до того — мок-скрипт.
    const r = mockBriefTurn(form, step, a)
    setMsgs([...msgs, { from: 'me', text: a }, { from: 'ai', text: r.reply }])
    setForm(r.form)
    setStep(r.step)
    setText('')
    if (r.step === BRIEF_QUESTIONS.length) onDone()
  }

  return (
    <section className="brief" aria-label="Brief chat">
      <div className="chat-head">
        <span className="label">Brief assistant</span>
        <MockTag />
      </div>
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
              <dd>{input.languages.join(', ')}</dd>
              <dt>Countries</dt>
              <dd>{input.targetCountries.map(countryName).join(', ')}</dd>
              <dt>Region</dt>
              <dd>{input.targetRegion || '—'}</dd>
              <dt>Budget</dt>
              <dd>{eur.format(input.budgetMinor / 100)}</dd>
              <dt>Reserve</dt>
              <dd>{input.reserveBps / 100} %</dd>
              <dt>Start</dt>
              <dd>{input.startDate}</dd>
            </dl>
            <p className="label">Not saved · saving is not connected yet</p>
          </li>
        )}
      </ol>
      <form className="ask-row" onSubmit={send}>
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={input ? 'The brief is complete' : picker ? 'Pick above or type your own…' : 'Answer the assistant…'}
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
