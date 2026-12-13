import type { Conversation, ConversationSummary, IntakeMessage, IntakeResponse } from '../api/types'
import { accountChats, addChat, adoptGuestChat, guestConversations, updateChat, type Session, type SavedRelease } from '../sessions/persist.ts'
import { conversationResult } from './intake.ts'

/** Account conversation operations used to keep browser chats on the server. */
interface ConversationApi {
  conversations(): Promise<ConversationSummary[]>
  conversation(id: string): Promise<Conversation>
  startConversation(messages: IntakeMessage[], sourceToken?: string): Promise<Conversation>
}

/** The latest complete turns a new stored conversation accepts; an even count keeps them alternating. */
export const importable = (messages: IntakeMessage[]): IntakeMessage[] => messages.length > 40 ? [...messages.slice(0, 2), ...messages.slice(-38)] : messages

/** Map verified source identity to the board without promoting an uploader to performer. */
export function releaseFromResult(result: IntakeResponse): SavedRelease | null {
  const source = result.source
  if (!result.brief || !source?.title) return null
  return { title: source.title, url: source.url, cover: source.coverUrl,
    source: source.provider, artistHint: source.artist, projectId: result.projectId,
    ...(source.artistRole === 'performer' && source.artist ? { artist: source.artist } : {}),
  }
}

/** Browser fields of a stored conversation. */
export function conversationSession(conversation: Conversation): Pick<Session, 'release' | 'intake' | 'conversation'> {
  return {
    release: conversation.release ? releaseFromResult(conversation.release) : null,
    intake: conversation.messages.length
      ? { messages: conversation.messages.map(({ role, content }) => ({ role, content })), result: conversationResult(conversation) }
      : undefined,
    conversation: { id: conversation.id, facts: conversation.facts },
  }
}

/** Import browser drafts and restore server conversations only while the workspace is active. */
export async function syncConversations(api: ConversationApi, active: () => boolean = () => true): Promise<void> {
  for (const chat of guestConversations()) {
    const stored = await api.startConversation(importable(chat.session.intake!.messages), chat.session.intake?.result?.sourceToken ?? undefined)
    if (!active()) return
    adoptGuestChat(chat, { ...chat.session, ...conversationSession(stored) })
  }
  for (const chat of accountChats()) {
    if (!chat.session.intake || chat.session.conversation) continue
    const stored = await api.startConversation(importable(chat.session.intake.messages), chat.session.intake.result?.sourceToken ?? undefined)
    if (!active()) return
    updateChat(chat.id, conversationSession(stored))
  }
  const known = new Set(accountChats().map((chat) => chat.session.conversation?.id))
  for (const summary of await api.conversations()) {
    if (!active()) return
    if (known.has(summary.id) || !summary.messageCount) continue
    const conversation = await api.conversation(summary.id)
    if (!active()) return
    addChat({ text: '', ...conversationSession(conversation) }, Date.parse(conversation.createdAt))
  }
}
