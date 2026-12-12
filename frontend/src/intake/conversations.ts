import type { Conversation, ConversationSummary, IntakeMessage } from '../api/types'
import { accountChats, addChat, adoptGuestChat, guestConversations, updateChat, type Session } from '../sessions/persist.ts'
import { conversationResult } from './intake.ts'

/** Account conversation operations used to keep browser chats on the server. */
export interface ConversationApi {
  conversations(): Promise<ConversationSummary[]>
  conversation(id: string): Promise<Conversation>
  startConversation(messages: IntakeMessage[]): Promise<Conversation>
}

/** The latest complete turns a new stored conversation accepts; an even count keeps them alternating. */
export const importable = (messages: IntakeMessage[]): IntakeMessage[] => messages.slice(-40)

/** Browser fields of a stored conversation. */
export function conversationSession(conversation: Conversation): Pick<Session, 'intake' | 'conversation'> {
  return {
    intake: conversation.messages.length
      ? { messages: conversation.messages.map(({ role, content }) => ({ role, content })), result: conversationResult(conversation) }
      : undefined,
    conversation: { id: conversation.id, facts: conversation.facts },
  }
}

/**
 * After sign-in, store this browser's conversations in the account and show the account's
 * other conversations here. Guest chats move into the account once stored.
 */
export async function syncConversations(api: ConversationApi): Promise<void> {
  for (const chat of guestConversations()) {
    const stored = await api.startConversation(importable(chat.session.intake!.messages))
    adoptGuestChat(chat, { ...chat.session, conversation: { id: stored.id, facts: stored.facts } })
  }
  for (const chat of accountChats()) {
    if (!chat.session.intake || chat.session.conversation) continue
    const stored = await api.startConversation(importable(chat.session.intake.messages))
    updateChat(chat.id, { conversation: { id: stored.id, facts: stored.facts } })
  }
  const known = new Set(accountChats().map((chat) => chat.session.conversation?.id))
  for (const summary of await api.conversations()) {
    if (known.has(summary.id) || !summary.messageCount) continue
    const conversation = await api.conversation(summary.id)
    addChat({ text: '', release: null, brief: null, ...conversationSession(conversation) }, Date.parse(conversation.createdAt))
  }
}
