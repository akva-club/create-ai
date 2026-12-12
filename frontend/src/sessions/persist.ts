

import { EMPTY_BRIEF, type BriefForm } from '../briefs/briefForm.ts'
import type { ConversationFact, IntakeMessage, IntakeResponse } from '../api/types'
import { isFact, isIntakeResponse } from '../intake/intake.ts'


export interface SavedRelease {
  title: string
  url: string | null
  cover: string | null
  source: string | null
  artistHint: string | null
  artist?: string
  projectId?: string | null
  uploadId?: string | null
}

export interface Msg {
  from: 'ai' | 'me'
  text: string
  /** Send time, epoch ms; absent on messages saved before it was recorded. */
  at?: number
}

export interface SavedBrief {
  msgs: Msg[]
  form: BriefForm
  revisionId?: string | null
  /** Completed without an account: the brief lives only in this browser and has no server revision. */
  local?: boolean

  text: string
}

/** The stage derives from state: no release means start, an unfinished brief means chat, otherwise the board; the section is in the #p= URL. */
export interface Session {
  /** Link draft on the start screen. */
  text: string
  release: SavedRelease | null
  brief: SavedBrief | null
  /** Confirmed turns; result is null when the server holds turns it has not answered here. `times[i]` is when `messages[i]`
   * was sent, in epoch milliseconds; account conversations and ones saved before times were kept lack it. */
  intake?: { messages: IntakeMessage[]; result: IntakeResponse | null; times?: number[] }
  /** The account conversation that stores these turns, with the facts it keeps. */
  conversation?: { id: string; facts: ConversationFact[] }
}

/** Longest conversation kept in the browser; matches the server limit. */
const MAX_MESSAGES = 200

let account: string | null = null
export const EMPTY: Session = { text: '', release: null, brief: null }

const obj = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v)
const str = (v: unknown): v is string => typeof v === 'string'
const http = (v: unknown) => v === null || (str(v) && /^https?:\/\//i.test(v))

function valid(d: unknown): d is Session {
  if (!obj(d) || !str(d.text)) return false
  if (d.intake !== undefined && (
    !obj(d.intake) || !Array.isArray(d.intake.messages) ||
    d.intake.messages.length < 2 || d.intake.messages.length > MAX_MESSAGES || d.intake.messages.length % 2 !== 0 ||
    !d.intake.messages.every((m, index) => obj(m) && m.role === (index % 2 === 0 ? 'user' : 'assistant') && str(m.content) && m.content.length > 0 && m.content.length <= 2000) ||
    (d.intake.result !== null && !isIntakeResponse(d.intake.result)) ||
    (d.intake.times !== undefined && !(Array.isArray(d.intake.times) && d.intake.times.length === d.intake.messages.length && d.intake.times.every(Number.isFinite)))
  )) return false
  if (d.conversation !== undefined && (
    !obj(d.conversation) || !str(d.conversation.id) || !Array.isArray(d.conversation.facts) || !d.conversation.facts.every(isFact)
  )) return false
  const r = d.release
  const b = d.brief
  if (r !== null && !(obj(r) && str(r.title) && http(r.url) && http(r.cover) && [r.source, r.artistHint].every((x) => x === null || str(x)))) return false
  if (b === null) return true
  const f = obj(b) ? b.form : null
  return (
    r !== null &&
    obj(b) &&
    Array.isArray(b.msgs) &&
    b.msgs.every((m) => obj(m) && (m.from === 'ai' || m.from === 'me') && str(m.text) && (m.at === undefined || Number.isFinite(m.at))) &&
    (b.local === undefined || typeof b.local === 'boolean') &&
    str(b.text) &&
    obj(f) &&
    Object.keys(EMPTY_BRIEF).every((k) => str(f[k]))
  )
}

/** Schema check on read: broken JSON or an old/foreign shape gives an empty session (start screen). */
export function parse(raw: string | null): Session {
  try {
    const d: unknown = JSON.parse(raw ?? 'null')
    return valid(d) ? d : EMPTY
  } catch {
    return EMPTY
  }
}

export const briefDone = (s: Session): boolean => !!s.brief?.revisionId || !!s.brief?.local


/** Release history (sidebar): each release is its own session; load/save work with the current one. */
export interface Chat {
  id: string
  /** Creation time, ms: list order. */
  at: number
  session: Session
  /** Sidebar section id; absent or deleted section means no section. */
  section?: string
  /** Hidden from the list, kept in "Archived". */
  archived?: boolean
}
export interface Section {
  id: string
  name: string
}
export interface Store {
  cur: string
  chats: Chat[]
  sections: Section[]
}

const HKEY = 'akva:history:v1'
const fresh = (session: Session = EMPTY): Chat => ({ id: crypto.randomUUID(), at: Date.now(), session })

/** History from localStorage; broken entries are dropped. Without history, one session from the old key (v1). */
export function parseStore(raw: string | null, legacy: string | null): Store {
  try {
    const d: unknown = JSON.parse(raw ?? 'null')
    if (obj(d) && str(d.cur) && Array.isArray(d.chats)) {
      const chats = d.chats.filter(
        (c): c is Chat =>
          obj(c) && str(c.id) && Number.isFinite(c.at) && valid(c.session) && (c.section === undefined || str(c.section)) && (c.archived === undefined || typeof c.archived === 'boolean'),
      )
      // Sections did not exist before v1 with sections: empty list.
      const sections = Array.isArray(d.sections) ? d.sections.filter((x): x is Section => obj(x) && str(x.id) && str(x.name)) : []
      if (chats.some((c) => c.id === d.cur)) return { cur: d.cur, chats, sections }
      if (chats.length) return { cur: chats[0].id, chats, sections }
    }
  } catch {
    // broken JSON: treated as empty history
  }
  const c = fresh(parse(legacy))
  return { cur: c.id, chats: [c], sections: [] }
}

let store: Store | null = null
const listeners = new Set<() => void>()
let version = 0

/** Select guest or account drafts and report whether the active identity changed. */
export function scopeToUser(userId: string | null): boolean {
  if (account === userId) return false
  account = userId
  store = null
  return true
}

/** Whether drafts belong to a signed-in account rather than this browser's guest history. */
export const signedIn = (): boolean => account !== null

/** Keep public browser drafts separate from every authenticated account's history. */
function historyKey(): string {
  return account === null ? HKEY : `${HKEY}:${encodeURIComponent(account)}`
}

function db(): Store {
  return (store ??= parseStore(localStorage.getItem(historyKey()), null))
}
const current = () => db().chats.find((c) => c.id === db().cur)!

function write() {
  version++
  listeners.forEach((f) => f())
  try {
    localStorage.setItem(historyKey(), JSON.stringify(store))
  } catch {
    // Quota/private mode: the stage just won't survive a reload, the page keeps working.
  }
}

export function load(): Session {
  return current().session
}

export function save(patch: Partial<Session>) {
  const c = current()
  c.session = { ...c.session, ...patch }
  write()
}



/** Whether a chat is kept in history: it has a release or a conversation stored in the account. */
export const started = (s: Session): boolean => !!s.release || !!s.conversation

/** New release; the current one stays in history. A draft that is not kept is cleared into the new release. */
export function newChat() {
  if (!started(load())) return save({ ...EMPTY, intake: undefined, conversation: undefined })
  const c = fresh()
  db().chats.push(c)
  db().cur = c.id
  write()
}

export function openChat(id: string) {
  if (db().chats.some((c) => c.id === id)) db().cur = id
  write()
}

const chat = (id: string) => db().chats.find((c) => c.id === id)

/** Deletes a release permanently. If the current one is deleted, the newest unarchived opens, or a new draft. */
export function deleteChat(id: string) {
  const d = db()
  d.chats = d.chats.filter((c) => c.id !== id)
  if (d.cur === id) {
    const next = d.chats.filter((c) => !c.archived).sort((a, b) => b.at - a.at)[0]
    if (next) d.cur = next.id
    else {
      const c = fresh()
      d.chats.push(c)
      d.cur = c.id
    }
  }
  write()
}

export function setArchived(id: string, archived: boolean) {
  const c = chat(id)
  if (c) c.archived = archived || undefined
  write()
}

/** section null removes it from a section. */
export function moveToSection(id: string, section: string | null) {
  const c = chat(id)
  if (c) c.section = section ?? undefined
  write()
}

export function addSection(name: string) {
  const s = { id: crypto.randomUUID(), name }
  db().sections.push(s)
  write()
  return s.id
}

export function renameSection(id: string, name: string) {
  const s = db().sections.find((x) => x.id === id)
  if (s) s.name = name
  write()
}

/** The section disappears; its releases return to the main list. */
export function deleteSection(id: string) {
  const d = db()
  d.sections = d.sections.filter((x) => x.id !== id)
  d.chats.forEach((c) => c.section === id && delete c.section)
  write()
}

export const sections = () => db().sections

/** For useSyncExternalStore in the sidebar. */
export const subscribe = (f: () => void) => (listeners.add(f), () => void listeners.delete(f))
export const getVersion = () => version

/** The signed-in account's chats. */
export const accountChats = (): readonly Chat[] => db().chats

/** Change one chat of the signed-in account. */
export function updateChat(id: string, patch: Partial<Session>): void {
  const c = chat(id)
  if (c) c.session = { ...c.session, ...patch }
  write()
}

/** Add a chat to the signed-in account's history without opening it. */
export function addChat(session: Session, at: number): void {
  db().chats.push({ ...fresh(session), at })
  write()
}

/** Guest chats with a conversation, which move to an account after sign-in. */
export function guestConversations(): Chat[] {
  return parseStore(localStorage.getItem(HKEY), null).chats.filter((c) => c.session.intake)
}

/** Move a guest chat into the signed-in account's history. */
export function adoptGuestChat(guest: Chat, session: Session): void {
  const rest = parseStore(localStorage.getItem(HKEY), null)
  rest.chats = rest.chats.filter((c) => c.id !== guest.id)
  if (!rest.chats.some((c) => c.id === rest.cur)) {
    const c = fresh()
    rest.chats.push(c)
    rest.cur = c.id
  }
  localStorage.setItem(HKEY, JSON.stringify(rest))
  db().chats.push({ ...guest, session })
  write()
}

/** Chat title: the release, otherwise the first message of the conversation. */
const title = (s: Session): string => s.release?.title ?? s.intake?.messages[0].content.slice(0, 80) ?? 'New conversation'

/** Chats for the list: newest first, only those with a release or a stored conversation. */
export const chats = () =>
  db()
    .chats.filter((c) => started(c.session))
    .sort((a, b) => b.at - a.at)
    .map((c) => ({
      id: c.id,
      title: title(c.session),
      conversationId: c.session.conversation?.id ?? null,
      active: c.id === db().cur,
      archived: !!c.archived,
      section: db().sections.some((x) => x.id === c.section) ? c.section! : null,
    }))
export type ChatItem = ReturnType<typeof chats>[number]
