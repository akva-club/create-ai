import { useEffect, useLayoutEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowUp, Paperclip, Square } from 'lucide-react'
import { DomainError, getApiClient } from '../api/client'
import type { Conversation, ConversationFact, IntakeMessage } from '../api/types'
import { IntakeAnalysis } from '../intake/IntakeAnalysis'
import { ConversationFacts } from '../intake/ConversationFacts'
import { conversationSession, importable } from '../intake/conversations'
import Brief from '../briefs/Brief'
import { load, save, signedIn, type Msg, type Session } from '../sessions/persist'
import { CHAT_MOVE, EASE_UI, finished } from './engine'
import { morphRow, rowPlace, type RowPlace } from './rowMorph'

export interface Release {
  title: string
  url: string | null
  file: File | null

  audioUrl: string | null

  cover: string | null
  source: string | null
  artistHint: string | null
  artist?: string
  projectId?: string | null
  uploadId?: string | null
}

const MAX = 20 * 1024 * 1024



function fromFile(f: File): Release | string {
  if (!/\.(wav|mp3)$/i.test(f.name)) return 'A WAV or MP3 file is required.'
  if (f.size > MAX) return 'The file is larger than 20 MiB.'
  return { title: f.name.replace(/\.[^.]+$/, ''), url: null, file: f, audioUrl: URL.createObjectURL(f), cover: null, source: null, artistHint: null }
}

export function AskBox({ release, onCreate, onBriefDone, onTalking }: { release: Release | null; onCreate(r: Release, history: Msg[]): void; onBriefDone(): void; onTalking(talking: boolean): void }) {
  const [api] = useState(getApiClient)
  const [text, setText] = useState(() => load().text)
  const [conversation, setConversation] = useState(() => load().intake ?? null)
  // The account conversation storing these turns; guests have none.
  const [memory, setMemory] = useState(() => load().conversation ?? null)
  const [pending, setPending] = useState(false)
  const [asked, setAsked] = useState('')
  // Why the last message got no reply: it stays in the open chat with this under it, and its text returns to the field.
  // Kept apart from `error`, which reports other actions (a file, a reload) in the form's own error line.
  const [replyError, setReplyError] = useState('')
  const launch = useRef<DOMRect | null>(null)
  // The bare field's input row on screen when the chat opens from it.
  const opened = useRef<RowPlace | null>(null)
  // The chat opens as soon as a message is sent; a failed reply is shown in it.
  const talking = !!conversation || pending || !!replyError
  useLayoutEffect(() => { if (!release) onTalking(talking) }, [release, talking, onTalking])
  // The chat panel opens at its full size: its backdrop fades in and the input row slides from the bare field to the panel bottom.
  // Only opacity and transform change per frame, plus the row's own sizes, so the panel and its log are not laid out again.
  useLayoutEffect(() => {
    const f = intake.current
    const from = opened.current
    opened.current = null
    const row = f?.querySelector<HTMLElement>('.ask-row')
    if (!talking || !f || !row || !from || matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const anims = [f.animate([{ opacity: 0 }, { opacity: 1 }], { ...CHAT_MOVE, pseudoElement: '::before' }), ...morphRow(row, from, false, CHAT_MOVE)]
    // A chat that closes again before it is open (a stopped request) drops the slide.
    return () => anims.forEach((a) => a.cancel())
  }, [talking])
  // The facts block appears once the account stores the conversation's first turn: it fades in rather than pushing in at once.
  const facts = !!(talking && memory)
  const hadFacts = useRef(facts)
  useLayoutEffect(() => {
    const appeared = facts && !hadFacts.current
    hadFacts.current = facts
    const block = intake.current?.querySelector('.intake-facts')
    if (!appeared || !block || matchMedia('(prefers-reduced-motion: reduce)').matches) return
    block.animate([{ opacity: 0, transform: 'translateY(8px)' }, { opacity: 1, transform: 'none' }], { duration: 260, easing: EASE_UI })
  }, [facts])
  const request = useRef<AbortController | null>(null)
  const [error, setError] = useState('')
  const [dragging, setDragging] = useState(false)
  const fileInput = useRef<HTMLInputElement>(null)

  const [reattached, setReattached] = useState<string | null>(null)
  const [reattachedFile, setReattachedFile] = useState<File | null>(null)
  useEffect(() => save({ text, intake: conversation ?? undefined, conversation: memory ?? undefined }), [text, conversation, memory])
  useEffect(() => () => { request.current?.abort(); request.current = null }, [])
  // A stored conversation may have new turns from another device: show the account's copy.
  useEffect(() => {
    const id = load().conversation?.id
    if (!signedIn() || !id) return
    let active = true
    api.conversation(id).then((stored) => active && show(stored), (failure: unknown) => active && setError(errorMessage(failure)))
    return () => { active = false }
  }, [api])
  const [badCover, setBadCover] = useState<string | null>(null)
  const intake = useRef<HTMLFormElement>(null)
  const box = useRef<HTMLElement>(null)

  // open: the release replaces an open intake chat, which is already laid out as the release block with the same input.
  // row: the bare field's input row, which the brief's row morphs from.
  const from = useRef<{ s: number; open: boolean; card?: DOMRect; cover?: DOMRect; title?: DOMRect; artist?: DOMRect; input?: DOMRect; row?: RowPlace } | null>(null)

  const ghost = useRef<HTMLElement | null>(null)
  const take = (r: Release | string, history: Session['intake'] | null = conversation) => {
    if (typeof r === 'string') return setError(r)
    setError('')
    setText('')
    const f = intake.current
    // Read from the DOM: take() also runs from submit(), whose closure predates the conversation opening.
    const open = !!f?.classList.contains('talking')
    const rect = (sel: string) => f?.querySelector(sel)?.getBoundingClientRect()
    const input = rect('.ask-row input[aria-label]')
    if (f && input)
      from.current = {
        s: input.width / f.querySelector<HTMLElement>('.ask-row input[aria-label]')!.offsetWidth,
        open,
        card: rect('.link-card'),
        cover: rect('.link-card .cover'),
        title: rect('.link-card h2'),
        artist: rect('.link-body > .muted'),
        input,
        row: rowPlace(f.querySelector('.ask-row')!),
      }
    // The open conversation carries on in the brief: nothing of it fades out, so it needs no ghost copy.
    if (f && !open && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
      const g = f.cloneNode(true) as HTMLElement
      g.classList.add('ghost')
      g.inert = true
      g.setAttribute('aria-hidden', 'true')
      g.querySelectorAll('iframe, audio').forEach((x) => x.remove())
      g.querySelector<HTMLInputElement>('.ask-row input[aria-label]')!.value = f.querySelector<HTMLInputElement>('.ask-row input[aria-label]')!.value
      f.after(g)
      ghost.current = g
    }
    onCreate(r, (history?.messages ?? []).map((m, i): Msg => ({ from: m.role === 'user' ? 'me' : 'ai', text: m.content, at: history?.times?.[i] })))
  }





  useLayoutEffect(() => {
    const el = box.current
    const f = from.current
    const g = ghost.current
    from.current = ghost.current = null
    if (!el || !f) return g?.remove()
    const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches
    // Nothing moves: only the release header takes the place of its skeleton.
    if (f.open) {
      const a = reduced ? null : el.querySelector('.ask-head')!.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 200, easing: EASE_UI })
      return () => a?.cancel()
    }
    if (reduced) {
      const a = el.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 200 })
      return () => a.cancel()
    }
    const D = 850
    const q = (sel: string) => el.querySelector<HTMLElement>(sel)
    const ui: KeyframeAnimationOptions = { duration: D, easing: EASE_UI }
    const shift = (E: DOMRect, S: DOMRect) => `translate(${(S.left - E.left) / f.s}px,${(S.top - E.top) / f.s}px)`

    const flip = (node: HTMLElement | null, S: DOMRect | undefined, k: (E: DOMRect) => [number, number], fade = false) => {
      if (!node || !S) return []
      const E = node.getBoundingClientRect()
      const [sx, sy] = k(E)
      const o = fade ? [{ opacity: 0 }, { opacity: 1 }] : [{}, {}]
      return [node.animate([{ transformOrigin: '0 0', transform: `${shift(E, S)} scale(${sx},${sy})`, ...o[0] }, { transformOrigin: '0 0', transform: 'none', ...o[1] }], ui)]
    }
    const byH = (S?: DOMRect) => (E: DOMRect): [number, number] => [S!.height / E.height, S!.height / E.height]
    const byW = (S?: DOMRect) => (E: DOMRect): [number, number] => [S!.width / E.width, S!.width / E.width]


    // The release block's backdrop fades in at its own size.
    const bg = [q('.ask-bg')!.animate([{ opacity: 0 }, { opacity: 1 }], ui)]
    const late = (node: Element | null, delay: number): Animation[] =>
      node ? [node.animate([{ opacity: 0, transform: 'translateY(10px)' }, { opacity: 1, transform: 'none' }], { duration: 450, delay, easing: 'cubic-bezier(.2,.8,.2,1)', fill: 'backwards' })] : []
    const label = q('.ask-title .label')

    const oldTitle = g?.querySelector<HTMLElement>('.link-card h2')
    const retitle = !!oldTitle && oldTitle.textContent !== q('.ask-title h1')?.textContent
    if (retitle) oldTitle.style.visibility = 'visible'
    const anims = [
      ...(g ? [g.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 300, easing: 'ease-out', fill: 'forwards' })] : []),
      ...bg,
      ...flip(q('.ask-head .cover'), f.cover, byW(f.cover)),
      ...flip(q('.ask-title h1'), f.title, byH(f.title), retitle),

      ...(f.artist ? flip(label, f.artist, () => [1, 1], true) : late(label, D * 0.6)),
      ...(f.row && q('.brief .ask-row') ? morphRow(q('.brief .ask-row')!, f.row, false, ui) : []),

      ...late(q('.ask-url') ?? q('.player'), D * 0.85),
      ...late(q('.chat-log'), D * 0.95),
    ]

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

  /** Show a stored conversation; turns it holds but has not answered here keep the browser's answer. */
  function show(stored: Conversation): void {
    const next = conversationSession(stored)
    setConversation((local) => next.intake ? {
      ...next.intake,
      result: next.intake.result ?? (local?.messages.length === next.intake.messages.length ? local.result : null),
    } : null)
    setMemory(next.conversation ?? null)
  }

  /** Explain a failed request; a conversation deleted elsewhere is unlinked so the next message stores it again. */
  function errorMessage(failure: unknown): string {
    if (failure instanceof DomainError && failure.code === 'NOT_FOUND') {
      setMemory(null)
      return 'This conversation is no longer in your account. Send a message to save it again.'
    }
    return failure instanceof Error ? failure.message : 'Task analysis failed.'
  }

  /** Store the facts the user keeps for this conversation. */
  async function saveFacts(facts: Pick<ConversationFact, 'key' | 'value'>[]): Promise<void> {
    if (!memory) return
    show(await api.updateConversationFacts(memory.id, facts))
  }

  /** Analyze one task through the backend and commit only a completed model response. */
  async function submit(event: FormEvent): Promise<void> {
    event.preventDefault()
    const message = text.trim()
    if (!message || request.current) return
    const controller = new AbortController()
    request.current = controller
    const messages: IntakeMessage[] = [...(conversation?.messages ?? []), { role: 'user', content: message }]
    const sentAt = Date.now()
    const bareRow = talking ? null : intake.current?.querySelector('.ask-row')
    opened.current = bareRow ? rowPlace(bareRow) : null
    launch.current = intake.current?.querySelector('.ask-row input[aria-label]')?.getBoundingClientRect() ?? null
    setAsked(message)
    setText('')
    setPending(true)
    setReplyError('')
    // In the same render as the chat opening: its slide-in reads the chat block's final board geometry.
    onTalking(true)
    setError('')
    let id = memory?.id
    try {
      let history: NonNullable<Session['intake']>
      if (signedIn()) {
        // Accounts store each turn; the server reads recent turns and the facts it keeps.
        if (!id) {
          const started = await api.startConversation(importable(conversation?.messages ?? []))
          id = started.id
          setMemory({ id, facts: started.facts })
        }
        const stored = await api.sendConversationMessage(id, message, controller.signal)
        if (controller.signal.aborted) return
        show(stored)
        // Saved now, not by the effect: a track opens the brief in this render, and it continues this conversation.
        save({ conversation: { id: stored.id, facts: stored.facts } })
        history = conversationSession(stored).intake ?? { messages: [], result: null }
      } else {
        const result = await api.analyzeIntake(messages, controller.signal)
        if (controller.signal.aborted) return
        // A conversation saved before send times were kept stays untimed rather than guessing its earlier times.
        const times = conversation && !conversation.times ? undefined : [...(conversation?.times ?? []), sentAt, Date.now()]
        history = { messages: [...messages, { role: 'assistant', content: result.reply }], result, times }
        setConversation(history)
      }
      // A recognized track continues straight into the brief, carrying this conversation along.
      const source = history.result?.source
      if (source?.kind === 'track' && source.title)
        take({ title: source.title, url: source.url, file: null, audioUrl: null,
          cover: source.coverUrl, source: source.provider, artistHint: source.artist }, history)
    } catch (failure: unknown) {
      if (controller.signal.aborted) return
      setText(message)
      // Another tab stored a turn first: show it in place of this message, so a retry continues from there.
      if (id && failure instanceof DomainError && failure.code === 'CONVERSATION_CHANGED') {
        setError(errorMessage(failure))
        api.conversation(id).then(show, (reload: unknown) => setError(errorMessage(reload)))
      } else setReplyError(errorMessage(failure))
    } finally {
      if (request.current === controller) {
        request.current = null
        setPending(false)
      }
    }
  }

  /** Cancel the pending analysis; the asked text returns to the input and nothing is committed. */
  function stop(): void {
    request.current?.abort()
    setText(asked)
  }

  const reattach = (f: File) => {
    const r = fromFile(f)
    if (typeof r === 'string') return setError(r)
    setError('')
    setReattached(r.audioUrl)
    setReattachedFile(f)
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
        <Brief release={{ ...release, file: release.file ?? reattachedFile }} onDone={onBriefDone} />
      </section>
    )
  }

  // Only file drags are intercepted: dropping text into the input keeps the native behavior.
  const row = (
    <div
      className={`ask-row${dragging ? ' dragging' : ''}`}
      onDragOver={(e) => {
        if (pending || !e.dataTransfer.types.includes('Files')) return
        e.preventDefault()
        setDragging(true)
      }}
      onDragLeave={(e) => !e.currentTarget.contains(e.relatedTarget as Node | null) && setDragging(false)}
      onDrop={(e) => {
        const f = e.dataTransfer.files[0]
        if (!f) return
        e.preventDefault()
        setDragging(false)
        take(fromFile(f))
      }}
    >
      <input value={text} onChange={(e) => setText(e.target.value)} placeholder={talking ? 'Tell me about the release…' : 'Describe your task or paste a track / TikTok profile link'} aria-label="Release task" maxLength={2000} aria-invalid={!!error} autoFocus />
      <input ref={fileInput} type="file" accept=".wav,.mp3,audio/wav,audio/mpeg" hidden disabled={pending} onChange={(e) => e.target.files?.[0] && take(fromFile(e.target.files[0]))} />
      {!talking && (
        <button type="button" className="btn-ghost square" aria-label="Attach a WAV/MP3 file up to 20 MiB" title="WAV/MP3 up to 20 MiB" onClick={() => fileInput.current?.click()}>
          <Paperclip size={18} />
        </button>
      )}
      {pending ? (
        <button type="button" className="btn-primary square" aria-label="Stop analysis" onClick={stop}>
          <Square size={14} fill="currentColor" />
        </button>
      ) : (
        <button type="submit" className="btn-primary square" disabled={!text.trim()} aria-label="Analyze task">
          <ArrowUp size={24} />
        </button>
      )}
    </div>
  )

  return (
    <form className={`ask intake${talking ? ' talking' : ''}`} onSubmit={submit} ref={intake}>
      {talking ? <>
        {/* The chat is laid out as the release block, so a recognized track opens it without moving the messages or the input:
            the release header's place is kept, with a skeleton while a reply is pending. */}
        <div className={`ask-head skeleton${pending ? '' : ' idle'}`} aria-hidden>
          <div className="cover" />
          <div className="ask-title">
            <h1><span /></h1>
            <p className="label"><span /></p>
            <p className="small ask-url"><span /></p>
          </div>
        </div>
        <div className="brief">
          <IntakeAnalysis messages={conversation?.messages ?? []} result={conversation?.result ?? null} pendingText={pending || replyError ? asked : null} failure={replyError} launch={launch} />
          {memory && <ConversationFacts facts={memory.facts} disabled={pending} onSave={saveFacts} />}
          {row}
        </div>
      </> : <>
        <h1 className="greet">Hi! What are we releasing?</h1>
        {row}
      </>}
      <p className="err" role="alert" aria-live="polite">
        {error}
      </p>
    </form>
  )
}
