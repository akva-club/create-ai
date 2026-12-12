import { useEffect, useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { ArrowUp, Paperclip, Square } from 'lucide-react'
import { getApiClient } from '../api/client'
import { errorText } from '../api/errors'
import type { BriefDraft, BriefDraftRequest, BriefRevision, ReleaseBrief } from '../api/types'
import Brief from '../briefs/Brief'
import { Loading } from '../common/ui'
import { BriefProgress } from '../intake/BriefProgress'
import { releaseFromResult } from '../intake/conversations'
import { ReleaseChat, type ReleaseChatState } from '../intake/ReleaseChat'
import { load, save, type SavedRelease } from '../sessions/persist'
import type { ProjectState } from '../projects/useProject'
import { CHAT_MOVE } from './engine'
import { morphRow, rowPlace, type RowPlace } from './rowMorph'

export type Release = SavedRelease

/** Submit one link and show its proposal, cards and optional discussion immediately. */
export function AskBox({ release, project, chat, brief, onCreate, onTalk }: {
  release: Release | null
  project: ProjectState
  chat: ReleaseChatState
  brief: ReleaseBrief | BriefRevision | null
  onCreate(release: Release): void
  /** The chat opens (the board fits the full-size release block) or closes back to the bare field. */
  onTalk(open: boolean): void
}): ReactNode {
  const [text, setText] = useState((): string => load().text)
  const [pending, setPending] = useState(false)
  const [draft, setDraft] = useState<BriefDraft | null>(null)
  const [error, setError] = useState('')
  const [uploading, setUploading] = useState(false)
  const [fileError, setFileError] = useState('')
  const [badCover, setBadCover] = useState<string | null>(null)
  const request = useRef<AbortController | null>(null)
  const result = chat.conversation?.result
  const paid = /^https?:\/\/(?:(?:www|m)\.)?tiktok\.com(?::(?:80|443))?\//i.test(text.trim())

  useEffect((): void => save({ text }), [text])
  useEffect(() => (): void => { request.current?.abort() }, [])
  // The chat opens as soon as the link is sent and stays open with the brief's progress or a failed step; only Stop returns to the bare field.
  const talking = pending || !!draft || !!error
  const panel = useRef<HTMLFormElement>(null)
  // The bare field's input row on screen when the chat opens from it.
  const opened = useRef<RowPlace | null>(null)
  // The chat panel's backdrop fades in and its input row slides from the bare field to the panel bottom.
  useLayoutEffect(() => {
    const form = panel.current
    const from = opened.current
    opened.current = null
    const row = form?.querySelector<HTMLElement>('.ask-row')
    if (!talking || !form || !row || !from || matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const bg = form.querySelector('.ask-bg')
    const log = form.querySelector('.release-log')
    const anims = [
      ...(bg ? [bg.animate([{ opacity: 0 }, { opacity: 1 }], CHAT_MOVE)] : []),
      ...morphRow(row, from, false, CHAT_MOVE),
      ...(log ? [log.animate([{ opacity: 0, transform: 'translateY(10px)' }, { opacity: 1, transform: 'none' }], CHAT_MOVE)] : []),
    ]
    // A chat that closes again before it is open (a stopped request) drops the slide.
    return (): void => anims.forEach((animation): void => animation.cancel())
  }, [talking])

  /** The priced submit button authorizes only this inspection. Chat never resubmits the link. */
  function submit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault()
    const url = text.trim()
    if (!url || request.current) return
    const bare = talking ? null : event.currentTarget.querySelector('.ask-row')
    opened.current = bare ? rowPlace(bare) : null
    if (!talking) onTalk(true)
    setDraft(null)
    void build({ messages: [{ role: 'user', content: url }], allowPaidSources: paid })
  }

  /** Run the brief one step per request; a failure keeps the finished steps for a retry. */
  async function build(input: BriefDraftRequest): Promise<void> {
    const controller = new AbortController()
    request.current = controller
    setPending(true)
    setError('')
    try {
      const api = getApiClient()
      let step = await api.draftBrief(input, controller.signal)
      while ('draft' in step) {
        if (controller.signal.aborted) return
        setDraft(step.draft)
        step = await api.draftBrief({ draftToken: step.draft.token }, controller.signal)
      }
      if (controller.signal.aborted) return
      setDraft(null)
      const release = releaseFromResult(step.result)
      if (release) onCreate(release)
      else onTalk(false)
      chat.start(step.result)
    } catch (failure: unknown) {
      if (!controller.signal.aborted) setError(errorText(failure))
    } finally {
      request.current = null
      setPending(false)
    }
  }

  /** Store the WAV/MP3 and open its release; a brief is built only from links. */
  async function attach(file: File): Promise<void> {
    if (uploading || request.current) return
    setUploading(true)
    setFileError('')
    try {
      const api = getApiClient()
      const upload = await api.uploadAudio(file)
      const artist = upload.tags.artist?.trim()
      if (!artist) throw new Error('The file has no artist tag. Add it to the file or paste a track link.')
      const title = upload.tags.title?.trim() || upload.filename.replace(/\.[^.]+$/, '')
      const project = await api.createProject({ title, artist, tags: [], sourceUrl: null, uploadId: upload.uploadId })
      onCreate({ title, url: null, cover: null, source: upload.filename, artistHint: null, artist, projectId: project.id, uploadId: upload.uploadId })
    } catch (failure: unknown) {
      setFileError(errorText(failure))
    } finally {
      setUploading(false)
    }
  }

  /** Drop the unfinished brief and return to the bare field with the link. */
  function stop(): void {
    request.current?.abort()
    setDraft(null)
    setError('')
    onTalk(false)
  }

  const clip = <label className={`ask-attach${uploading || pending ? ' busy' : ''}`} title={uploading ? 'Uploading…' : 'Attach WAV/MP3'}>
    <Paperclip size={18} aria-hidden />
    <input type="file" accept=".wav,.mp3,audio/wav,audio/mpeg" aria-label="Attach WAV/MP3" disabled={uploading || pending}
      onChange={(event): void => { const file = event.target.files?.[0]; event.target.value = ''; if (file) void attach(file) }} />
  </label>

  const linkRow = <div className="ask-row">
    {clip}
    <input type="url" pattern="https?://.+" required value={text} onChange={(event): void => setText(event.target.value)}
      placeholder="Paste a track link or attach WAV/MP3" aria-label="Track link" maxLength={2000} aria-invalid={!!error} autoFocus />
    <button type="submit" className={paid ? 'btn-primary paid-link' : 'btn-primary square'} disabled={!text.trim()}
      aria-label={paid ? 'Get brief for up to one credit' : 'Get brief'}>{paid && '1 credit'}<ArrowUp size={18} /></button>
  </div>

  // The link waits in the chat as the first message while the brief is built step by step under it. A failed step
  // keeps its progress for a retry, and the link stays in the field to start over.
  if (talking) return <form className="ask release-panel" onSubmit={submit} ref={panel}>
    <div className="ask-bg" aria-hidden />
    <div className="release-chat opening">
      <div className="release-log" role="log" aria-label="Release conversation">
        <p className="user"><b>You</b> {text.trim()}</p>
        <BriefProgress draft={draft} pending={pending} error={draft ? error : ''} onRetry={(): void => { if (draft && !request.current) void build({ draftToken: draft.token }) }} />
      </div>
      {error && !draft && <p className="err" role="alert">{error}</p>}
      {pending ? <div className="ask-row">
        {clip}
        <input type="text" aria-label="Ask a question or add details" placeholder="Ask a question or add details" disabled />
        <button type="button" className="btn-primary square" aria-label="Stop waiting" onClick={stop}><Square size={15} /></button>
      </div> : linkRow}
    </div>
  </form>

  if (!release && chat.account) return <section className="ask intake has-result">
    <ReleaseChat chat={chat} label="Continue this conversation" />
  </section>

  if (!release || (!brief && !release.projectId)) return (
    <form className={`ask intake${result && !result.brief ? ' has-result' : ''}`} onSubmit={submit}>
      <h1 className="greet">Hi! What are we releasing?</h1>
      {result && !result.brief && <div className="intake-result">
        <p className="intake-reply">{result.reply}</p>
        {result.source && <p className="small"><a href={result.source.url} target="_blank" rel="noreferrer">{result.source.provider}</a></p>}
      </div>}
      {linkRow}
      {fileError && <p className="err" role="alert">{fileError}</p>}
    </form>
  )

  return <section className="ask release-panel" aria-label="Release">
    <div className="ask-bg" aria-hidden />
    <div className="ask-head">
      <div className="cover" aria-hidden>
        {release.cover && release.cover !== badCover
          ? <img src={release.cover} alt="" referrerPolicy="no-referrer" onError={(): void => setBadCover(release.cover)} />
          : <span className="disc" />}
      </div>
      <div className="ask-title">
        <h1 title={release.title}>{release.title}</h1>
        <p className="label">{[release.source, release.artist ?? (release.artistHint ? `Source author: ${release.artistHint}` : null)].filter(Boolean).join(' · ')}</p>
      </div>
    </div>
    <div className="intake-result">
      {brief ? <Brief brief={brief} source={result?.source} budget={project.project?.budget} /> : !project.error && (
        project.project ? <p className="muted" role="status">This project has no saved brief.</p> : <Loading label="Loading the brief" />
      )}
      {project.error && <p className="err" role="alert">{project.error} <button type="button" onClick={project.reload}>Retry</button></p>}
    </div>
    {result?.brief && <ReleaseChat chat={chat} label="Ask a question or add details" />}
  </section>
}
