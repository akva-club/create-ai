import type { ClipEdit } from './clip'

/** A video file in a draft, without its bytes. */
export interface SourceFile {
  id: string
  name: string
  duration: number
  width: number
  height: number
}

/** A music file in a draft, without its bytes. */
export interface TrackFile {
  id: string
  name: string
  duration: number
  peaks: number[]
}

/** What the editor needs to reopen a project's edit. Undo history is not kept. */
export interface Draft {
  edit: ClipEdit
  sources: SourceFile[]
  tracks: TrackFile[]
}

const DB = 'clip-editor'
const DRAFTS = 'drafts'
const FILES = 'files'

/** Resolve with a request's result; reject with its error. */
function done<T>(request: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error)
  })
}

/** Report write failures on abort, when the transaction's error is available. */
function committed(tx: IDBTransaction): Promise<void> {
  return new Promise((resolve, reject) => {
    tx.oncomplete = (): void => resolve()
    tx.onabort = (): void => reject(new Error(
      'The editor could not write to browser storage. Check free space or open a non-private window.',
      { cause: tx.error },
    ))
  })
}

let opened: Promise<IDBDatabase> | null = null

/** The editor's IndexedDB database, opened once per page. */
function database(): Promise<IDBDatabase> {
  opened ??= new Promise((resolve, reject) => {
    const request = indexedDB.open(DB, 1)
    request.onupgradeneeded = () => {
      request.result.createObjectStore(DRAFTS)
      request.result.createObjectStore(FILES)
    }
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error)
  })
  return opened
}

/**
 * One project's draft in this browser's IndexedDB: the edit and file details under the project key, and the opened
 * files' bytes by file id. Every method rejects with the storage error, e.g. when the browser's quota is full.
 */
export class DraftStore {
  constructor(private readonly key: string) {}

  /** The saved draft and its files, or null when there is none. Rejects when a file the draft uses is missing. */
  async load(): Promise<{ draft: Draft; files: Map<string, Blob> } | null> {
    const db = await database()
    const tx = db.transaction([DRAFTS, FILES])
    const draft = (await done(tx.objectStore(DRAFTS).get(this.key))) as Draft | undefined
    if (!draft) return null
    const files = new Map<string, Blob>()
    for (const { id, name } of [...draft.sources, ...draft.tracks]) {
      const blob = (await done(tx.objectStore(FILES).get(id))) as Blob | undefined
      if (!blob) throw new Error(`The saved draft is missing ${name}.`)
      files.set(id, blob)
    }
    return { draft, files }
  }

  /** Keep a file's bytes under `id`. */
  async putFile(id: string, file: Blob): Promise<void> {
    const tx = (await database()).transaction(FILES, 'readwrite')
    tx.objectStore(FILES).put(file, id)
    await committed(tx)
  }

  /** Replace the saved draft. */
  async save(draft: Draft): Promise<void> {
    const tx = (await database()).transaction(DRAFTS, 'readwrite')
    tx.objectStore(DRAFTS).put(draft, this.key)
    await committed(tx)
  }

  /** Delete the draft and the files it lists, plus `extra` file ids opened since it was last saved. */
  async clear(extra: string[] = []): Promise<void> {
    const db = await database()
    const draft = (await done(db.transaction(DRAFTS).objectStore(DRAFTS).get(this.key))) as Draft | undefined
    const tx = db.transaction([DRAFTS, FILES], 'readwrite')
    tx.objectStore(DRAFTS).delete(this.key)
    for (const id of new Set([...(draft ? [...draft.sources, ...draft.tracks].map((f) => f.id) : []), ...extra])) tx.objectStore(FILES).delete(id)
    await committed(tx)
  }
}
