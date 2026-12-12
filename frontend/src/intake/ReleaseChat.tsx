import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { ArrowUp, Square } from 'lucide-react'
import type { BriefSection, Conversation, ConversationFact, IntakeResponse, IntakeMessage } from '../api/types'
import { getApiClient } from '../api/client'
import { DomainError, errorText } from '../api/errors'
import { chatContext } from './intake'
import { ConversationFacts } from './ConversationFacts'
import { conversationSession, importable } from './conversations'
import { load, save, type Session, type ReleaseConversation } from '../sessions/persist'
import { Thinking } from '../common/ui'

const INTAKE_STEPS = ['Reading your message', 'Fetching source data', 'Reviewing your project', 'Finding your audience', 'Drafting a reply']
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
          updated = await getApiClient().sendConversationMessage(account.id, content.trim(), controller.signal, revisionId, section ?? undefined)
        } catch (failure: unknown) {
          if (failure instanceof DomainError && (failure.code === 'STALE_BRIEF' || failure.code === 'CONVERSATION_CHANGED')) {
            await resync(account.id)
            throw new Error('The release changed meanwhile and is now up to date. Check the latest reply, then send your message again.')
          }
          throw failure
        }
        if (controller.signal.aborted) return false
        restore(updated)
        if (updated.release && updated.release.revisionId !== revisionId) await reload()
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
  const log = useRef<HTMLDivElement>(null)
  const history = chat.conversation?.messages
  const messages = chat.conversation?.result?.brief ? history?.slice(2) : history
  useEffect(() => {
    const element = log.current
    if (!element) return
    element.scrollTop = element.scrollHeight
    let pinned = true
    /** Follow rewrapped messages only when the user is reading the latest turn. */
    function onScroll(): void {
      if (element) pinned = element.scrollHeight - element.clientHeight - element.scrollTop < 4
    }
    const observer = new ResizeObserver((): void => {
      if (pinned) element.scrollTop = element.scrollHeight
    })
    element.addEventListener('scroll', onScroll)
    observer.observe(element)
    return (): void => {
      element.removeEventListener('scroll', onScroll)
      observer.disconnect()
    }
  }, [history])

  /** Keep failed messages editable for an intentional retry. */
  async function submit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault()
    if (await chat.send(text, section)) setText('')
  }

  return <div className="release-chat">
    {chat.account && !chat.conversation?.result?.brief && <ConversationFacts
      facts={chat.account.facts} disabled={chat.pending} onSave={chat.saveFacts} />}
    {!!messages?.length && <div className="release-log" role="log" ref={log} aria-label="Release conversation">
      {messages.map((message, index): ReactNode => <p key={index} className={message.role}>
        <b>{message.role === 'user' ? 'You' : 'Assistant'}</b> {message.content}
      </p>)}
    </div>}
    {chat.pending && (chat.conversation?.result?.brief
      ? <Thinking label="Updating the brief" steps={BRIEF_STEPS} />
      : <Thinking label="Reading sources and analyzing your task" steps={INTAKE_STEPS} />)}
    {chat.error && <p className="err" role="alert">{chat.error}</p>}
    <form className="ask-row" onSubmit={submit}>
      <input type="text" aria-label={label} placeholder={label} maxLength={2000}
        value={text} onChange={(event): void => setText(event.target.value)} disabled={chat.pending} />
      {/* Keep the stop button from becoming a submit button during the same click. */}
      {chat.pending ? <button key="stop" type="button" className="btn-primary square" aria-label="Stop waiting" onClick={chat.stop}><Square size={15} /></button>
        : <button key="send" type="submit" className="btn-primary square" aria-label="Send message" disabled={!text.trim()}><ArrowUp size={18} /></button>}
    </form>
  </div>
}
