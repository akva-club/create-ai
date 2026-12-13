import { useEffect, useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { ArrowUp, Square } from 'lucide-react'
import type { BriefSection, Conversation, ConversationFact, IntakeResponse, IntakeMessage } from '../api/types'
import { getApiClient } from '../api/client'
import { DomainError, errorText } from '../api/errors'
import { chatContext, paidLink } from './intake'
import { ConversationFacts } from './ConversationFacts'
import { conversationSession, importable } from './conversations'
import { load, save, type Session, type ReleaseConversation } from '../sessions/persist'
import { Thinking } from '../common/ui'

const INTAKE_STEPS = ['Reading your message', 'Fetching source data', 'Reviewing your project', 'Finding your audience', 'Drafting a reply']
/** How long a new chat message takes to grow into place. */
const GROW_MS = 360
const BRIEF_STEPS = ['Reading your answer', 'Updating the brief', 'Checking what is still missing', 'Drafting the next question']

export interface ReleaseChatState {
  conversation: ReleaseConversation | null
  start(result: IntakeResponse): void
  account: Session['conversation']
  stop(): void
  saveFacts(values: Pick<ConversationFact, 'key' | 'value'>[]): Promise<void>
  pending: boolean
  error: string
  /** ``section`` is the release tab the user has open, or null on the board. */
  send(text: string, section: BriefSection | null): Promise<boolean>
}

/** Keep the release discussion on the brief while the user navigates between cards. */
export function useReleaseChat(reload: () => Promise<void>): ReleaseChatState {
  const [conversation, setConversation] = useState<ReleaseConversation | null>(() => load().intake ?? null)
  const [account, setAccount] = useState(() => load().conversation)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const request = useRef<AbortController | null>(null)
  // Stop only stops waiting: the server can still store the turn and a new brief revision.
  const unsynced = useRef(false)
  /** Apply a complete server turn only to the same conversation and release. */
  function restore(stored: Conversation): void {
    const current = load()
    if (stored.id !== current.conversation?.id || (stored.release?.projectId ?? null) !== (current.intake?.result?.projectId ?? null)) {
      throw new Error('The reply belongs to a different release.')
    }
    const next = conversationSession(stored)
    save(next)
    setAccount(next.conversation)
    setConversation(next.intake ?? null)
  }

  useEffect(() => {
    let active = true
    const id = load().conversation?.id
    if (id) {
      setPending(true)
      getApiClient().conversation(id).then((stored): void => {
        if (active) restore(stored)
      }).catch((failure: unknown): void => {
        if (active) setError(errorText(failure))
      }).finally((): void => { if (active) setPending(false) })
    }
    return (): void => { active = false; request.current?.abort() }
  }, [])

  /** Initialize one history with the inspected link and first generated proposal. */
  function start(result: IntakeResponse): void {
    const next: ReleaseConversation = { result, messages: [
      { role: 'user', content: result.source?.url ?? load().text },
      { role: 'assistant', content: result.reply },
    ] }
    const stored = result.conversationId ? { id: result.conversationId, facts: [] } : undefined
    save({ intake: next, conversation: stored })
    setAccount(stored)
    setConversation(next)
    setError('')
  }

  /** Store user-corrected memory separately from the campaign's revision history. */
  async function saveFacts(values: Pick<ConversationFact, 'key' | 'value'>[]): Promise<void> {
    if (!account || pending) throw new Error('Conversation is unavailable.')
    const updated = await getApiClient().updateConversationFacts(account.id, values)
    if (load().conversation?.id !== account.id) return
    const stored = { id: account.id, facts: updated.facts }
    save({ conversation: stored })
    setAccount(stored)
  }

  /** Read the stored conversation and brief again, including any turn this page did not see. */
  async function resync(id: string): Promise<void> {
    restore(await getApiClient().conversation(id))
    unsynced.current = false
    await reload()
  }

  /** Send only user-initiated turns. Keep the existing board on failure. */
  async function send(content: string, section: BriefSection | null): Promise<boolean> {
    const current = conversation?.result
    if (!conversation || (!account && !current?.sourceToken) || pending || !content.trim() || request.current) return false
    const controller = new AbortController()
    request.current = controller
    setPending(true)
    setError('')
    try {
      if (account) {
        if (unsynced.current) await resync(account.id)
        const revisionId = load().intake?.result?.revisionId ?? undefined
        let updated: Conversation
        try {
          // Sending a TikTok link from an account is the confirmation to read it for one credit.
          updated = await getApiClient().sendConversationMessage(account.id, content.trim(), controller.signal, revisionId, section ?? undefined, paidLink(content))
        } catch (failure: unknown) {
          if (failure instanceof DomainError && (failure.code === 'STALE_BRIEF' || failure.code === 'CONVERSATION_CHANGED')) {
            await resync(account.id)
            throw new Error('The release changed meanwhile and is now up to date. Check the latest reply, then send your message again.')
          }
          throw failure
        }
        if (controller.signal.aborted) return false
        restore(updated)
        // A chat edit can save a new brief revision or a new budget allocation.
        if (updated.release) await reload()
        return true
      }
      if (!current?.sourceToken) throw new Error('Release context is missing.')
      const result = await getApiClient().analyzeIntake({
        messages: chatContext(conversation.messages, content.trim()), sourceToken: current.sourceToken,
        ...(section ? { section } : {}),
      }, controller.signal)
      if (controller.signal.aborted) return false
      if (!result.brief || result.projectId !== current.projectId || result.source?.url !== current.source?.url) {
        throw new Error('The reply belongs to a different release.')
      }
      const turn: IntakeMessage[] = [{ role: 'user', content: content.trim() }, { role: 'assistant', content: result.reply }]
      const next = { result, messages: importable([...conversation.messages, ...turn]) }
      save({ intake: next })
      setConversation(next)
      return true
    } catch (failure: unknown) {
      if (!controller.signal.aborted) setError(errorText(failure))
      return false
    } finally {
      request.current = null
      setPending(false)
    }
  }

  /** Stop waiting for the reply; the next message first reads what the server stored. */
  function stop(): void {
    if (!request.current) return
    request.current.abort()
    if (account) unsynced.current = true
  }

  return { conversation, account, start, pending, error, send, saveFacts, stop }
}

/** Show optional chat under the brief without prompting on entry. */
export function ReleaseChat({ chat, label, section }: {
  chat: ReleaseChatState
  label: string
  /** The open release tab the next message is about, or null on the board. */
  section: BriefSection | null
}): ReactNode {
  const [text, setText] = useState('')
  // The sent message shows in the log at once, until the stored history grows past where it was sent.
  const [outgoing, setOutgoing] = useState<{ content: string, at: number } | null>(null)
  const log = useRef<HTMLDivElement>(null)
  const pinned = useRef(true)
  // A new message is easing the log to its end; nothing else may jump the scroll meanwhile.
  const easing = useRef(false)
  const shown = useRef(-1)
  const waitHeight = useRef(0)
  const history = chat.conversation?.messages
  const stored = (chat.conversation?.result?.brief ? history?.slice(2) : history) ?? []
  const sending = chat.pending && !!outgoing && stored.length === outgoing.at
  const messages = sending && outgoing ? [...stored, { role: 'user', content: outgoing.content }] : stored
  // The pending status sits last in the log until the reply takes its place.
  const waiting = chat.pending && (!outgoing || sending) ? (chat.conversation?.result?.brief ? 'brief' : 'intake') : null
  const hasLog = messages.length > 0 || !!waiting

  useEffect(() => {
    const element = log.current
    if (!element) return
    if (!easing.current) {
      element.scrollTop = element.scrollHeight
      pinned.current = true
    }
    /** Follow rewrapped messages only when the user is reading the latest turn. */
    let last = element.scrollTop
    function onScroll(): void {
      if (!element) return
      // Collapsing the brief can reduce scrollTop while the last message is still in view.
      if (element.scrollHeight - element.clientHeight - element.scrollTop < 4) pinned.current = true
      else if (element.scrollTop < last - 1) pinned.current = false
      last = element.scrollTop
    }
    const observer = new ResizeObserver((): void => {
      if (!pinned.current || easing.current) return
      element.scrollTop = element.scrollHeight
      // Another layout change can arrive before the browser delivers this scroll event.
      last = element.scrollTop
    })
    element.addEventListener('scroll', onScroll)
    observer.observe(element)
    // Loading the chat font can rewrap messages without resizing the log itself.
    for (const message of element.querySelectorAll(':scope > p')) observer.observe(message)
    return (): void => {
      element.removeEventListener('scroll', onScroll)
      observer.disconnect()
    }
  }, [history, hasLog])

  // Remember the status height for the reply to grow from, and follow its new steps.
  useEffect(() => {
    const element = log.current
    const status = element?.querySelector<HTMLElement>(':scope > .thinking')
    if (!element || !status) return
    const observer = new ResizeObserver((): void => {
      waitHeight.current = status.offsetHeight
      if (pinned.current && !easing.current) element.scrollTop = element.scrollHeight
    })
    observer.observe(status)
    return (): void => observer.disconnect()
  }, [waiting])

  // A new message grows into place and lifts the earlier ones; a reply grows from the status it replaces.
  useLayoutEffect(() => {
    const element = log.current
    const added = messages.length === shown.current + 1
    shown.current = messages.length
    const item = element?.querySelectorAll<HTMLElement>(':scope > p')[messages.length - 1]
    if (!element || !added || !item) return
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) {
      element.scrollTop = element.scrollHeight
      return
    }
    const gap = parseFloat(getComputedStyle(element).rowGap) || 0
    const start = item.classList.contains('assistant') && waitHeight.current
      ? { height: `${waitHeight.current}px` }
      : { height: '0px', paddingTop: '0px', paddingBottom: '0px', marginTop: `${-gap}px` }
    const grow = item.animate([{ ...start, opacity: 0 }, { height: `${item.offsetHeight}px`, opacity: 1 }], { duration: GROW_MS, easing: 'cubic-bezier(0.2, 0.8, 0.2, 1)' })
    let frame = 0
    easing.current = true
    /** Ease the log from wherever the user was reading to its end, following the message as it grows. */
    function follow(): void {
      if (!element) return
      const before = element.scrollTop
      const distance = element.scrollHeight - element.clientHeight - before
      if (distance > 0.5) element.scrollTop += Math.max(distance * 0.18, Math.min(distance, 1))
      // A fractional end the scroll cannot reach stops the loop once it no longer moves.
      if (grow.playState === 'running' || element.scrollTop !== before) {
        frame = requestAnimationFrame(follow)
        return
      }
      easing.current = false
      pinned.current = true
    }
    follow()
    return (): void => {
      cancelAnimationFrame(frame)
      easing.current = false
    }
  }, [messages.length])

  // Only an account can pay; a guest's TikTok link stays an unread reference.
  const paid = !!chat.account && paidLink(text)

  /** Show the message in the log while it is sent; a failed message returns to the field for an intentional retry. */
  async function submit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault()
    const sent = text
    setOutgoing({ content: sent.trim(), at: stored.length })
    setText('')
    if (!await chat.send(sent, section)) setText(sent)
    setOutgoing(null)
  }

  return <div className="release-chat">
    {chat.account && !chat.conversation?.result?.brief && <ConversationFacts
      facts={chat.account.facts} disabled={chat.pending} onSave={chat.saveFacts} />}
    {hasLog && <div className="release-log" role="log" ref={log} aria-label="Release conversation">
      {messages.map((message, index): ReactNode => <p key={index} className={message.role}>
        <b>{message.role === 'user' ? 'You' : 'Assistant'}</b>{message.content}
      </p>)}
      {waiting && (waiting === 'brief'
        ? <Thinking label="Updating the brief" steps={BRIEF_STEPS} />
        : <Thinking label="Reading sources and analyzing your task" steps={INTAKE_STEPS} />)}
    </div>}
    {chat.error && <p className="err" role="alert">{chat.error}</p>}
    <form className="ask-row" onSubmit={submit}>
      <input type="text" aria-label={label} placeholder={label} maxLength={2000}
        value={text} onChange={(event): void => setText(event.target.value)} disabled={chat.pending} />
      {/* Keep the stop button from becoming a submit button during the same click. */}
      {chat.pending ? <button key="stop" type="button" className="btn-primary square" aria-label="Stop waiting" onClick={chat.stop}><Square size={14} fill="currentColor" /></button>
        : <button key="send" type="submit" className={paid ? 'btn-primary paid-link' : 'btn-primary square'} disabled={!text.trim()}
          aria-label={paid ? 'Send and read the TikTok link for one credit' : 'Send message'}>{paid && '1 credit'}<ArrowUp size={18} /></button>}
    </form>
  </div>
}
