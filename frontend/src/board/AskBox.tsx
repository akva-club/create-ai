import { useEffect, useId, useLayoutEffect, useRef, useState, type FocusEvent, type FormEvent, type KeyboardEvent, type ReactNode } from 'react'
import { ArrowUp, ChevronDown, Eye, Paperclip, Pin, Square } from 'lucide-react'
import { getApiClient } from '../api/client'
import { errorText } from '../api/errors'
import type { ArtistSearch, BriefDraft, BriefDraftRequest, BriefRevision, BriefSection, ReleaseBrief } from '../api/types'
import { isMusic } from '../briefs/promotion'
import Brief from '../briefs/Brief'
import { Loading } from '../common/ui'
import { ArtistBrowser } from '../intake/ArtistBrowser'
import { BriefProgress } from '../intake/BriefProgress'
import { paidLink } from '../intake/intake'
import { releaseFromResult } from '../intake/conversations'
import { ReleaseChat, type ReleaseChatState } from '../intake/ReleaseChat'
import { load, save, type SavedRelease } from '../sessions/persist'
import type { ProjectState } from '../projects/useProject'
import { CHAT_MOVE } from './engine'
import { morphRow, rowPlace, type RowPlace } from './rowMorph'

/** Submit one link and show its proposal, cards and optional discussion immediately. */
export function AskBox({ release, project, chat, brief, preview, section, onCreate, onSkipBrief, onPlan, onTalk }: {
  release: SavedRelease | null
  project: ProjectState
  chat: ReleaseChatState
  brief: ReleaseBrief | BriefRevision | null
  preview: boolean
  /** The release tab open beside the chat, or null on the board. */
  section: BriefSection | null
  onCreate(release: SavedRelease): void
  onSkipBrief?(): void
  onPlan(): void
  /** The chat opens (the board fits the full-size release block) or closes back to the bare field. */
  onTalk(open: boolean): void
}): ReactNode {
  const [text, setText] = useState((): string => load().text)
  const [pending, setPending] = useState(false)
  const [draft, setDraft] = useState<BriefDraft | null>(null)
  const [browser, setBrowser] = useState<ArtistSearch | null>(null)
  const [error, setError] = useState('')
  const [uploading, setUploading] = useState(false)
  const [fileError, setFileError] = useState('')
  const [badCover, setBadCover] = useState<string | null>(null)
  const briefId = useId()
  const briefBar = useRef<HTMLButtonElement>(null)
  const [briefOpen, setBriefOpen] = useState(false)
  const request = useRef<AbortController | null>(null)
  // The song file the current brief is built from, shown as the first chat message in place of a link.
  const [song, setSong] = useState<string | null>(null)
  const result = chat.conversation?.result
  const paid = paidLink(text)

  useEffect((): void => save({ text }), [text])
  useEffect(() => (): void => { request.current?.abort() }, [])
  // The chat opens as soon as the link is sent and stays open with the brief's progress or a failed step; only Stop returns to the bare field.
  const talking = pending || !!draft || !!error
  const panel = useRef<HTMLFormElement>(null)
  // The input row on screen just before the chat opens (the bare field's) or closes (the panel's).
  const opened = useRef<RowPlace | null>(null)
  // Opening: the chat panel's backdrop fades in and its input row slides from the bare field to the panel bottom.
  // Closing (Stop): the bare field's row slides back from the panel bottom and its greeting fades in.
  useLayoutEffect(() => {
    const form = panel.current
    const from = opened.current
    opened.current = null
    const row = form?.querySelector<HTMLElement>('.ask-row')
    if (!form || !row || !from || matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const fade = (el: Element | null, keys: Keyframe[]): Animation[] => (el ? [el.animate(keys, CHAT_MOVE)] : [])
    const anims = talking ? [
      ...fade(form.querySelector('.ask-bg'), [{ opacity: 0 }, { opacity: 1 }]),
      ...morphRow(row, from, CHAT_MOVE),
      ...fade(form.querySelector('.release-log'), [{ opacity: 0, transform: 'translateY(10px)' }, { opacity: 1, transform: 'none' }]),
    ] : [
      ...morphRow(row, from, CHAT_MOVE),
      ...fade(form.querySelector('.greet'), [{ opacity: 0 }, { opacity: 1 }]),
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
    setBrowser(null)
    setDraft(null)
    setSong(null)
    void build({ messages: [{ role: 'user', content: url }], allowPaidSources: paid })
  }

  /** Run the brief one step per request; a failure keeps the finished steps for a retry. */
  async function build(input: BriefDraftRequest, filename?: string): Promise<void> {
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
        if (step.draft.promotion === null) return
        const search = step.draft.research
        if (search) setBrowser(search)
        else if (!step.draft.source.artistSources?.length) {
          setBrowser(previous => previous?.code ? previous : null)
        }
        const waiting = step.draft.waiting === 'lyrics'
        if (search && !search.code || waiting) {
          // A disconnected or collapsed viewer must not stall the draft; a transcript takes longer than a page.
          await new Promise<void>((resolve) => window.setTimeout(resolve, waiting ? 3000 : 2000))
          if (controller.signal.aborted) return
        }
        step = await api.draftBrief({
          draftToken: step.draft.token,
          ...(search?.code ? { researchAction: 'skip' } : {}),
        }, controller.signal)
      }
      if (controller.signal.aborted) return
      setDraft(null)
      setBrowser(null)
      const release = releaseFromResult(step.result)
      const upload = 'uploadId' in input ? input.uploadId : null
      if (release) onCreate(upload ? { ...release, url: null, source: filename ?? release.source, uploadId: upload } : release)
      else onTalk(false)
      chat.start(step.result)
    } catch (failure: unknown) {
      if (!controller.signal.aborted) setError(errorText(failure))
    } finally {
      if (request.current === controller) {
        request.current = null
        setPending(false)
      }
    }
  }

  /**
   * Store the WAV/MP3 and build its brief like a link's. A file without an artist tag is looked up on
   * the web by its title, then by a line it sings; an unrecognized song is briefed from its lyrics.
   */
  async function attach(file: File): Promise<void> {
    if (uploading || request.current) return
    setUploading(true)
    setFileError('')
    let upload
    try {
      upload = await getApiClient().uploadAudio(file)
    } catch (failure: unknown) {
      setFileError(errorText(failure))
      return
    } finally {
      setUploading(false)
    }
    const bare = talking ? null : panel.current?.querySelector('.ask-row')
    opened.current = bare ? rowPlace(bare) : null
    if (!talking) onTalk(true)
    setBrowser(null)
    setDraft(null)
    setSong(upload.filename)
    void build({ uploadId: upload.uploadId }, upload.filename)
  }

  /** Skip only browser work or the wait for a transcript, keeping the inspected source and any paid lookup. */
  function skipResearch(): void {
    if (!draft?.research && !draft?.waiting) return
    request.current?.abort()
    void build({ draftToken: draft.token, researchAction: 'skip' })
  }

  /** Cancel any known browser job and return to the original link. */
  function stop(): void {
    const row = panel.current?.querySelector('.ask-row')
    opened.current = row ? rowPlace(row) : null
    request.current?.abort()
    request.current = null
    setPending(false)
    if (draft?.research?.jobId && !draft.research.code) {
      void getApiClient().draftBrief({ draftToken: draft.token, researchAction: 'skip' }, AbortSignal.timeout(15000))
        .catch((failure: unknown): void => setFileError(errorText(failure)))
    }
    setDraft(null)
    setBrowser(null)
    setError('')
    setSong(null)
    onTalk(false)
  }

  const clip = <label className={`ask-attach${uploading || pending || draft ? ' busy' : ''}`} title={uploading ? 'Uploading…' : 'Attach WAV/MP3'}>
    <Paperclip size={18} aria-hidden />
    <input type="file" accept=".wav,.mp3,audio/wav,audio/mpeg" aria-label="Attach WAV/MP3" disabled={uploading || pending || !!draft}
      onChange={(event): void => { const file = event.target.files?.[0]; event.target.value = ''; if (file) void attach(file) }} />
  </label>

  const linkRow = <div className="ask-row">
    {clip}
    <input type="url" pattern="https?://.+" required value={text} onChange={(event): void => setText(event.target.value)}
      placeholder={preview ? 'Paste a link' : 'Paste a music, YouTube or TikTok link'} aria-label="Project link" maxLength={2000} aria-invalid={!!error} autoFocus />
    <button type="submit" className={paid ? 'btn-primary paid-link' : 'btn-primary square'} disabled={!text.trim()}
      aria-label={paid ? 'Get brief for up to one credit' : 'Get brief'}>{paid && '1 credit'}<ArrowUp size={18} /></button>
  </div>

  // The link waits in the chat as the first message while the brief is built step by step under it. A failed step
  // keeps its progress for a retry, and the link stays in the field to start over.
  if (talking) return <form className="ask release-panel" onSubmit={submit} ref={panel}>
    <div className="ask-bg" aria-hidden />
    <div className="release-chat opening">
      <div className="release-log" role="log" aria-label="Release conversation">
        <p className="user"><b>You</b> {song ?? text.trim()}</p>
        <BriefProgress draft={draft} pending={pending} error={draft ? error : ''} onSkip={skipResearch}
          onChoose={promotion => {
            if (draft && !request.current) void build({ draftToken: draft.token, promotion })
          }}
          onRetry={(): void => {
            if (draft && !request.current) void build({ draftToken: draft.token })
          }} />
      </div>
      {error && !draft && <p className="err" role="alert">{error}</p>}
      {pending || draft ? <div className="ask-row">
        {clip}
        <input type="text" aria-label="Project link" value={song ?? text} disabled />
        <button type="button" className="btn-primary square" aria-label="Stop waiting" onClick={stop}><Square size={14} fill="currentColor" /></button>
      </div> : linkRow}
    </div>
    {browser?.jobId && <ArtistBrowser search={browser} sources={draft?.source.artistSources} />}
  </form>

  const skipBrief = onSkipBrief && <p className="skip-brief">
    To preview the board without a link, <button type="button" onClick={onSkipBrief}>skip the brief</button>.
  </p>

  if (!release && chat.account) return <section className="ask intake has-result">
    <ReleaseChat chat={chat} label="Continue this conversation" section={null} />
    {skipBrief}
  </section>

  if (!release || (!brief && !release.projectId)) return (
    <form className={`ask intake${result && !result.brief ? ' has-result' : ''}`} onSubmit={submit} ref={panel}>
      {preview ? <>
        <div className="ask-bg" aria-hidden />
        <div className="preview-welcome">
          <div className="preview-label"><Eye size={16} aria-hidden /> Board preview</div>
          <h1 className="greet">What do you want to promote?</h1>
          <p>Open a card for a quick guide or paste a music, YouTube or TikTok link to create your brief.</p>
        </div>
      </> : <h1 className="greet">What do you want to promote?</h1>}
      {result && !result.brief && <div className="intake-result">
        <p className="intake-reply">{result.reply}</p>
        {result.source && <p className="small"><a href={result.source.url} target="_blank" rel="noreferrer">{result.source.provider}</a></p>}
      </div>}
      {linkRow}
      {skipBrief}
      {fileError && <p className="err" role="alert">{fileError}</p>}
    </form>
  )

  /** Give the conversation its full height when the user returns to the composer. */
  const foldBrief = (event: FocusEvent<HTMLElement>): void => {
    if (!(event.target instanceof HTMLTextAreaElement || event.target instanceof HTMLInputElement)) return
    setBriefOpen(false)
    event.currentTarget.querySelectorAll<HTMLDetailsElement>('.brief details[open]').forEach((d) => { d.open = false })
  }

  /** Close the pinned brief without also closing the board section beside it. */
  function dismissBrief(event: KeyboardEvent<HTMLDivElement>): void {
    if (event.key !== 'Escape' || !briefOpen) return
    event.stopPropagation()
    setBriefOpen(false)
    briefBar.current?.focus()
  }

  return <section className="ask release-panel" aria-label="Release" onFocus={foldBrief}>
    <div className="ask-bg" aria-hidden />
    <div className="ask-head">
      <div className="cover" aria-hidden>
        {release.cover && release.cover !== badCover
          ? <img src={release.cover} alt="" referrerPolicy="no-referrer" onError={(): void => setBadCover(release.cover)} />
          : !isMusic(brief) ? <span className="project-initial">{Array.from(release.title)[0]}</span> : <span className="disc" />}
      </div>
      <div className="ask-title">
        <h1 title={release.title}>{release.title}</h1>
        <p className="label">{[release.source, release.artist ?? (release.artistHint ? release.artistHint : null)].filter(Boolean).join(' · ')}</p>
      </div>
    </div>
    <div className="brief-fold" onKeyDown={dismissBrief}>
      {brief && <button type="button" className="brief-bar" ref={briefBar} aria-controls={briefId}
        aria-expanded={briefOpen} onClick={(): void => setBriefOpen(!briefOpen)}>
        <Pin size={18} aria-hidden />
        <span className="brief-caption">
          <strong>Pinned brief</strong>
          {!briefOpen && <span aria-hidden>{brief.freeText}</span>}
        </span>
        <ChevronDown size={18} aria-hidden />
      </button>}
      <div className="intake-result" id={briefId}>
        {brief ? <Brief brief={brief} source={result?.source} budget={project.project?.budget} /> : !project.error && (
          project.project ? <p className="muted" role="status">This project has no saved brief.</p> : <Loading label="Loading the brief" />
        )}
        {brief && project.project && <button type="button" className="btn-primary brief-plan" onClick={onPlan}>
          {project.project.campaigns.length ? 'View my posts' : 'Plan my posts'}
        </button>}
        {project.error && <p className="err" role="alert">{project.error} <button type="button" onClick={project.reload}>Retry</button></p>}
      </div>
    </div>
    {result?.brief && <ReleaseChat chat={chat} label="Ask a question or add details" section={section} />}
    {skipBrief}
  </section>
}
