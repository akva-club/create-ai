import { useEffect, useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { ArrowUp, Square } from 'lucide-react'
import { EMPTY_BRIEF, countryName, parseBrief, type BriefForm } from './briefForm'
import { load, save, signedIn, type Msg } from '../sessions/persist'
import { INTAKE_MESSAGE_CHARS, intakeWindow } from '../intake/intake'
import { ConversationFacts } from '../intake/ConversationFacts'
import { importable } from '../intake/conversations'
import { DomainError, getApiClient } from '../api/client'
import type { BriefRevision, ConversationFact, IntakeMessage } from '../api/types'
import type { Release } from '../board/AskBox'
import { EASE_UI } from '../board/engine'

const eur = new Intl.NumberFormat('en', { style: 'currency', currency: 'EUR' })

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


/** Whether a draft form holds exactly the fields of a stored brief revision. */
function sameBrief(form: BriefForm, brief: BriefRevision): boolean {
  const input = parseBrief(form).input
  return !!input && JSON.stringify(input) === JSON.stringify({
    freeText: brief.freeText, genre: brief.genre, keywords: brief.keywords, languages: brief.languages,
    targetCountries: brief.targetCountries, targetRegion: brief.targetRegion, budgetMinor: brief.budgetMinor,
    reserveBps: brief.reserveBps, startDate: brief.startDate,
  })
}

/** A brief message as a conversation turn. */
const turn = (m: Msg): IntakeMessage => ({ role: m.from === 'me' ? 'user' : 'assistant', content: m.text })

// Hover tooltip on the send time: "Dec 12, 2026, 4:46 PM".
const SENT_AT = new Intl.DateTimeFormat('en-US', { dateStyle: 'medium', timeStyle: 'short' })
const RELATIVE = new Intl.RelativeTimeFormat('en', { numeric: 'auto' })
const UNITS: [Intl.RelativeTimeFormatUnit, number][] = [['year', 31536e6], ['month', 2592e6], ['week', 6048e5], ['day', 864e5], ['hour', 36e5], ['minute', 6e4]]

/** Formats how long ago `at` was, relative to `now`: "3 minutes ago", "yesterday", "just now". */
function ago(at: number, now: number): string {
  const elapsed = now - at
  const unit = UNITS.find(([, ms]) => elapsed >= ms)
  return unit ? RELATIVE.format(-Math.floor(elapsed / unit[1]), unit[0]) : 'just now'
}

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
  // A saved brief is known from the draft at once; its revision details arrive with the project.
  const [revisionId, setRevisionId] = useState(saved?.revisionId ?? null)
  const [guest] = useState(() => !signedIn())
  const [local, setLocal] = useState(saved?.local ?? false)
  const [msgs, setMsgs] = useState<Msg[]>(() => saved?.msgs ?? [])
  // The account conversation the brief chat continues; guests have none.
  const [memory, setMemory] = useState(() => load().conversation ?? null)
  useEffect(() => save({ conversation: memory ?? undefined }), [memory])
  const [form, setForm] = useState(saved?.form ?? EMPTY_BRIEF)
  const [text, setText] = useState(saved?.text ?? '')
  const [answerError, setAnswerError] = useState('')
  // Clock for the "time ago" line: refreshed when a message is hovered.
  const [now, setNow] = useState(Date.now)
  // The model reply comes from POST /api/intake/; the sent answer is shown with typing dots until it arrives.
  const [typing, setTyping] = useState(false)
  const request = useRef<AbortController | null>(null)
  useEffect(() => () => request.current?.abort(), [])
  const log = useRef<HTMLOListElement>(null)
  // The form holds a saved brief (server revision or finished guest brief); while it is incomplete the chat runs.
  const input = parseBrief(form).input

  const launch = useRef<DOMRect | null>(null)
  // What was on screen when the chat opened: it appears at once, without the bubble pop-in or a scroll animation.
  const [opened] = useState(() => msgs.length)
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
  // While the block narrows (board entry, panel drag) lines rewrap and the log grows: a log read to the end stays at the end,
  // otherwise its messages jump by whole lines each frame.
  useEffect(() => {
    const el = log.current!
    let pinned = true
    const onScroll = () => void (pinned = el.scrollHeight - el.clientHeight - el.scrollTop < 4)
    const ro = new ResizeObserver(() => void (pinned && (el.scrollTop = el.scrollHeight)))
    el.addEventListener('scroll', onScroll)
    ro.observe(el)
    return () => {
      el.removeEventListener('scroll', onScroll)
      ro.disconnect()
    }
  }, [])
  useEffect(() => save({ brief: { msgs, form, text, revisionId, local: local || undefined } }), [msgs, form, text, revisionId, local])
  useEffect(() => {
    if (!release.projectId) return
    let active = true
    api.project(release.projectId).then((project) => {
      if (!active) return
      setTitle(project.title)
      setArtist(project.artist)
      // A draft whose form matches the stored brief is that brief, even if an earlier visit lost its revision id.
      if (project.brief && (saved?.revisionId || sameBrief(saved?.form ?? EMPTY_BRIEF, project.brief))) {
        setRevision(project.brief)
        setRevisionId(project.brief.id)
        const brief = project.brief
        setForm({ freeText: brief.freeText, genre: brief.genre, keywords: brief.keywords.join(', '),
          languages: brief.languages.join(', '), countries: brief.targetCountries.join(', '),
          region: brief.targetRegion, budget: (brief.budgetMinor / 100).toFixed(2),
          reserve: (brief.reserveBps / 100).toFixed(2), startDate: brief.startDate })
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
      setRevisionId(saved.id)
      save({ brief: { msgs, form, text, revisionId: saved.id } })
      onDone()
    } catch (failure: unknown) {
      setSaveError(failure instanceof Error ? failure.message : 'The brief could not be saved.')
    } finally {
      setSaving(false)
    }
  }

  /** Open the board for a guest; the brief stays in this browser until the user signs in and saves it. */
  function continueAsGuest(): void {
    setLocal(true)
    onDone()
  }

  /** Reopen the chat without altering any saved server revision. */
  function editBrief(): void {
    setRevision(null)
    setRevisionId(null)
    setLocal(false)
    setSaveError('')
    setForm(EMPTY_BRIEF)
  }

  const send = (e: FormEvent) => {
    e.preventDefault()
    void answer(text.trim())
  }
  /** Store the facts the user keeps for this conversation. */
  async function saveFacts(facts: Pick<ConversationFact, 'key' | 'value'>[]): Promise<void> {
    if (!memory) return
    const stored = await api.updateConversationFacts(memory.id, facts)
    setMemory({ id: stored.id, facts: stored.facts })
  }

  /** Send the message to the backend model and commit it with the reply; a failure returns it to the input. */
  async function answer(a: string): Promise<void> {
    if (!a || input || request.current) return
    launch.current = document.querySelector('.brief .ask-row input')?.getBoundingClientRect() ?? null
    const controller = new AbortController()
    request.current = controller
    const sent: Msg[] = [...msgs, { from: 'me', text: a, at: Date.now() }]
    setMsgs(sent)
    setText('')
    setAnswerError('')
    setTyping(true)
    try {
      let reply: string
      if (signedIn()) {
        // Accounts continue the stored conversation: the server keeps the turns and the facts.
        let id = memory?.id
        if (!id) {
          const started = await api.startConversation(importable(msgs.map(turn)))
          id = started.id
          setMemory({ id, facts: started.facts })
        }
        const stored = await api.sendConversationMessage(id, a, controller.signal)
        if (controller.signal.aborted) return
        setMemory({ id: stored.id, facts: stored.facts })
        reply = stored.messages[stored.messages.length - 1].content
      } else {
        const result = await api.analyzeIntake(intakeWindow(sent.map(turn)), controller.signal)
        if (controller.signal.aborted) return
        reply = result.reply
      }
      setMsgs([...sent, { from: 'ai', text: reply, at: Date.now() }])
    } catch (failure: unknown) {
      if (controller.signal.aborted) return
      setMsgs(msgs)
      setText(a)
      // A conversation deleted elsewhere is unlinked, so the next message stores it again.
      if (failure instanceof DomainError && failure.code === 'NOT_FOUND') setMemory(null)
      setAnswerError(failure instanceof Error ? failure.message : 'The reply could not be loaded.')
    } finally {
      if (request.current === controller) {
        request.current = null
        setTyping(false)
      }
    }
  }
  // Stop while the reply is pending: the request is cancelled and the answer returns to the input, as if it was never sent.
  const stop = () => {
    const sent = msgs[msgs.length - 1]
    request.current?.abort()
    request.current = null
    setTyping(false)
    if (sent?.from !== 'me') return
    setMsgs(msgs.slice(0, -1))
    setText(sent.text)
  }

  return (
    <section className="brief" aria-label="Campaign brief">
      <ol className="chat-log" ref={log} aria-live="polite">
        {msgs.map((m, i) => (
          <li key={i} className={`msg ${m.from}${settled(i < opened)}`} onMouseEnter={() => setNow(Date.now())}>
            {m.text}
            {m.at !== undefined && (
              <time className="msg-at" dateTime={new Date(m.at).toISOString()} data-at={SENT_AT.format(m.at)}>
                {ago(m.at, now)}
              </time>
            )}
          </li>
        ))}
        {typing && (
          <li className="msg ai typing" role="status">
            Thinking<span /><span /><span />
          </li>
        )}
        {answerError && (
          <li className="msg ai">
            <p className="err" role="alert">{answerError}</p>
          </li>
        )}
        {!typing && input && (
          <li className={`msg ai${settled(msgs.length === opened)}`}>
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
            {revisionId ? <p className="label" role="status">Saved{revision && ` · revision ${revision.version}`}</p>
              : local ? <p className="label" role="status">Kept in this browser</p>
              : guest ? <button type="button" className="btn-primary" onClick={continueAsGuest}>Continue to board</button> : <>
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
      {memory && <ConversationFacts facts={memory.facts} disabled={typing} onSave={saveFacts} />}
      <form className="ask-row" onSubmit={send}>
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={input ? 'The brief is complete' : 'Tell me about the release…'}
          aria-label="Message"
          maxLength={INTAKE_MESSAGE_CHARS}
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
