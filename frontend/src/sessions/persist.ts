import { isJsonObject } from '../common/json.ts'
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

/** Actual chat messages remain bound to one track and account. */
export interface ReleaseConversation {
  result: IntakeResponse | null
  messages: IntakeMessage[]
  times?: number[]
}

export interface Session {
  /** Link draft on the start screen. */
  text: string
  release: SavedRelease | null
  intake?: ReleaseConversation
  conversation?: { id: string; facts: ConversationFact[] }
}

const MAX_MESSAGES = 200
let account: string | null = null
const EMPTY: Session = { text: '', release: null }

/** Recognize stored text without coercing external values. */
const str = (v: unknown): v is string => typeof v === 'string'
/** Accept a missing source or a web URL for saved source links and covers. */
const http = (v: unknown): boolean => v === null || (str(v) && /^https?:\/\//i.test(v))

/** Validate a saved source before matching it to an account and a proposal. */
function isRelease(value: unknown): value is SavedRelease {
  return isJsonObject(value) && str(value.title) && http(value.url) && http(value.cover) &&
    [value.source, value.artistHint].every((item) => item === null || str(item)) &&
    (value.artist === undefined || str(value.artist)) &&
    [value.projectId, value.uploadId].every((id) => id === undefined || id === null || str(id))
}

/** Require complete alternating turns and a matching timestamp for each timed message. */
function isReleaseConversation(value: unknown): value is ReleaseConversation {
  if (!isJsonObject(value) || !Array.isArray(value.messages)) return false
  const { messages, times, result } = value
  return messages.length >= 2 && messages.length <= MAX_MESSAGES && messages.length % 2 === 0 &&
    messages.every((message, index) => isJsonObject(message) && message.role === (index % 2 === 0 ? 'user' : 'assistant') &&
      str(message.content) && message.content.length > 0 && message.content.length <= 2000) &&
    (times === undefined || (Array.isArray(times) && times.length === messages.length && times.every(Number.isFinite))) &&
    (result === null || isIntakeResponse(result))
}

/** Restore only recognized session fields and reject mismatched projects or conversations. */
export function storedSession(value: unknown): Session | null {
  if (!isJsonObject(value) || !str(value.text)) return null
  const { release, intake, conversation } = value
  if (release !== null && !isRelease(release)) return null
  if (intake !== undefined && !isReleaseConversation(intake)) return null
  const session: Session = {
    text: value.text,
    release: release ? { title: release.title, url: release.url, cover: release.cover,
      source: release.source, artistHint: release.artistHint,
      ...(release.artist !== undefined ? { artist: release.artist } : {}),
      ...(release.projectId !== undefined ? { projectId: release.projectId } : {}),
      ...(release.uploadId !== undefined ? { uploadId: release.uploadId } : {}),
    } : null,
  }
  if (conversation !== undefined) {
    if (!isJsonObject(conversation) || !str(conversation.id) ||
        !Array.isArray(conversation.facts) || !conversation.facts.every(isFact)) return null
    session.conversation = { id: conversation.id, facts: conversation.facts }
  }
  const result = intake?.result
  if (result?.brief && (!release || release.url !== result.source?.url ||
      (release.projectId ?? null) !== result.projectId || (session.conversation?.id ?? null) !== result.conversationId)) return null
  if (intake) session.intake = intake
  return session
}

/** Release history (sidebar): each release is its own session; load/save work with the current one. */
interface Chat {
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
interface Store {
  cur: string
  chats: Chat[]
  sections: Section[]
}

const HKEY = 'akva:history:v1'

/** Give each new chat its own local identity, creation time and draft. */
const fresh = (session: Session = { ...EMPTY }): Chat => ({ id: crypto.randomUUID(), at: Date.now(), session })

/** Restore valid chats from the current history and select an existing chat or a fresh draft. */
export function parseStore(raw: string | null): Store {
  let data: unknown
  try {
    data = JSON.parse(raw ?? 'null')
  } catch (error) {
    if (!(error instanceof SyntaxError)) throw error
  }
  if (isJsonObject(data) && str(data.cur) && Array.isArray(data.chats)) {
    const chats: Chat[] = []
    for (const entry of data.chats) {
      if (!isJsonObject(entry) || !str(entry.id) || typeof entry.at !== 'number' || !Number.isFinite(entry.at) ||
          (entry.section !== undefined && !str(entry.section)) ||
          (entry.archived !== undefined && typeof entry.archived !== 'boolean')) continue
      const session = storedSession(entry.session)
      if (session) chats.push({
        id: entry.id, at: entry.at, session,
        ...(entry.section !== undefined ? { section: entry.section } : {}),
        ...(entry.archived !== undefined ? { archived: entry.archived } : {}),
      })
    }
    if (chats.length) {
      const sections = Array.isArray(data.sections)
        ? data.sections.filter((x): x is Section => isJsonObject(x) && str(x.id) && str(x.name)) : []
      const cur = chats.find((chat) => chat.id === data.cur) ?? chats[0]
      return { cur: cur.id, chats, sections }
    }
  }
  const chat = fresh()
  return { cur: chat.id, chats: [chat], sections: [] }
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

/** Keep every workspace's drafts and video activity separate. */
export function accountKey(key: string, owner = account): string {
  return owner === null ? key : `${key}:${encodeURIComponent(owner)}`
}

/** Read only the active identity’s history on first access. */
function db(): Store {
  return (store ??= parseStore(localStorage.getItem(accountKey(HKEY))))
}

/** Find a chat in the active history without reading another account’s storage. */
const chat = (id: string): Chat | undefined => db().chats.find((c) => c.id === id)

/** Persist the active account history and notify the sidebar of changes. */
function write(): boolean {
  version++
  listeners.forEach((f) => f())
  try {
    localStorage.setItem(accountKey(HKEY), JSON.stringify(store))
    return true
  } catch {
    // Quota/private mode: the stage just won't survive a reload, the page keeps working.
    return false
  }
}

/** Move folders and local chat state only after the server confirmed the guest transfer. */
export function moveGuestHistory(guestId: string): void {
  if (!account || account === guestId) return
  const key = accountKey(HKEY, guestId)
  const raw = localStorage.getItem(key)
  if (!raw) return
  const guest = parseStore(raw)
  const target = db()
  const known = new Set(target.chats.map(c => c.session.conversation?.id))
  for (const section of guest.sections) {
    if (!target.sections.some(s => s.id === section.id)) target.sections.push(section)
  }
  for (const item of guest.chats) {
    if (!item.session.conversation || known.has(item.session.conversation.id)) continue
    target.chats.push(item)
    if (item.id === guest.cur) target.cur = item.id
  }
  if (write()) localStorage.removeItem(key)
}

/** Read the active draft without changing history. */
export function load(): Session {
  return chat(db().cur)!.session
}

/** Apply a partial edit to the current session and persist the history. */
export function save(patch: Partial<Session>): void {
  const c = chat(db().cur)!
  c.session = { ...c.session, ...patch }
  write()
}

/** Whether a chat is kept in history: it has a release or a conversation stored in the account. */
export const started = (s: Session): boolean => !!s.release || !!s.conversation

/** New release; the current one stays in history. A draft that is not kept is cleared into the new release. */
export function newChat(): void {
  if (!started(load())) return save({ ...EMPTY, intake: undefined, conversation: undefined })
  const c = fresh()
  db().chats.push(c)
  db().cur = c.id
  write()
}

/** Open an existing chat in the active history. */
export function openChat(id: string): void {
  if (chat(id)) db().cur = id
  write()
}

/** The release (chat) whose project this is, if it is in this browser's history. */
export function chatOfProject(projectId: string): string | null {
  return db().chats.find((c) => c.session.release?.projectId === projectId)?.id ?? null
}

/** Deletes a release permanently. If the current one is deleted, the newest unarchived opens, or a new draft. */
export function deleteChat(id: string): void {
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

/** Hide or restore a chat without losing its contents. */
export function setArchived(id: string, archived: boolean): void {
  const c = chat(id)
  if (c) c.archived = archived || undefined
  write()
}

/** section null removes it from a section. */
export function moveToSection(id: string, section: string | null): void {
  const c = chat(id)
  if (c) c.section = section ?? undefined
  write()
}

/** Create an empty sidebar section and return its identity. */
export function addSection(name: string): string {
  const s = { id: crypto.randomUUID(), name }
  db().sections.push(s)
  write()
  return s.id
}

/** Rename a sidebar section without moving its releases. */
export function renameSection(id: string, name: string): void {
  const s = db().sections.find((x) => x.id === id)
  if (s) s.name = name
  write()
}

/** The section disappears; its releases return to the main list. */
export function deleteSection(id: string): void {
  const d = db()
  d.sections = d.sections.filter((x) => x.id !== id)
  d.chats.forEach((c) => c.section === id && delete c.section)
  write()
}

/** List the active account's sections in sidebar order. */
export const sections = (): readonly Section[] => db().sections

/** Subscribe to history changes until the sidebar releases the listener. */
export function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return (): void => { listeners.delete(listener) }
}

/** Provide a stable snapshot to React until the history changes. */
export const getVersion = (): number => version

/** The current workspace's chats. */
export const accountChats = (): readonly Chat[] => db().chats

/** Change one chat of the current workspace. */
export function updateChat(id: string, patch: Partial<Session>): void {
  const c = chat(id)
  if (c) c.session = { ...c.session, ...patch }
  write()
}

/** Add a chat to the current workspace's history without opening it. */
export function addChat(session: Session, at: number): void {
  db().chats.push({ ...fresh(session), at })
  write()
}

/** Browser-only conversations to import into the active workspace. */
export function guestConversations(): Chat[] {
  return parseStore(localStorage.getItem(HKEY)).chats.filter((c) => c.session.intake)
}

/** Move a guest chat into the current workspace's history. */
export function adoptGuestChat(guest: Chat, session: Session): void {
  const rest = parseStore(localStorage.getItem(HKEY))
  const wasCurrent = rest.cur === guest.id
  rest.chats = rest.chats.filter((c) => c.id !== guest.id)
  if (!rest.chats.some((c) => c.id === rest.cur)) {
    const c = fresh()
    rest.chats.push(c)
    rest.cur = c.id
  }
  localStorage.setItem(HKEY, JSON.stringify(rest))
  db().chats.push({ ...guest, session })
  if (wasCurrent && session.release) db().cur = guest.id
  write()
}

/** Chat title: the release, otherwise the first message of the conversation. */
const title = (s: Session): string => s.release?.title ?? s.intake?.messages[0]?.content.slice(0, 80) ?? 'New conversation'

export interface ChatItem {
  id: string
  title: string
  conversationId: string | null
  active: boolean
  archived: boolean
  section: string | null
}

/** List started chats newest first, grouping them only under existing sections. */
export function chats(): ChatItem[] {
  const history = db()
  const sectionIds = new Set(history.sections.map(section => section.id))
  return history.chats
    .filter((c) => started(c.session))
    .sort((a, b) => b.at - a.at)
    .map((c) => ({
      id: c.id,
      title: title(c.session),
      conversationId: c.session.conversation?.id ?? null,
      active: c.id === history.cur,
      archived: !!c.archived,
      section: c.section !== undefined && sectionIds.has(c.section) ? c.section : null,
    }))
}
