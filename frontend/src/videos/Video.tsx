import { Activity, useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { ChevronDown, Clapperboard, Download, Film, History, Lightbulb, Music, RefreshCw, Scissors, Upload as UploadIcon, Wand2 } from 'lucide-react'
import { getApiClient } from '../api/client'
import type { LyricLine, Project, TemplateSourceInput, VideoRenderConfig, VideoTemplate } from '../api/types'
import { compact, shortDateTime } from '../common/format'
import { errorText } from '../api/errors'
import { Badge, Empty, Button, ErrorText, Field, Select, ToolButtons } from '../common/ui'
import ClipEditor from './ClipEditor'
import { LANGS, templateLanguage } from './language'
import { SCENE_NAMES, active as inProgress, pending, queued, sceneClips } from './progress'
import { useVideoActivity } from './VideoActivity'
import { GenerationProgress } from './VideoProgressPanel'
import Research, { type PickedIdea } from '../research/Research'

/** The lyrics sung during each scene when the clip starts at `start`. */
function sungPerScene(scenes: VideoTemplate['data']['scenes'], lines: LyricLine[], start: number): string[] {
  return scenes.map(({ startSecond, endSecond }) => lines
    .filter((l) => l.start < start + endSecond && l.end > start + startSecond)
    .map((l) => l.text).join(' / '))
}
// Background/accent pairs from the spec (RGB), the same as in the renderer.
type Palette = VideoRenderConfig['palette']
const PALETTES: Record<Palette, { name: string; bg: string; accent: string }> = {
  mint: { name: 'Mint', bg: 'rgb(13 30 30)', accent: 'rgb(163 243 197)' },
  violet: { name: 'Violet', bg: 'rgb(27 21 47)', accent: 'rgb(207 183 255)' },
  sunset: { name: 'Sunset', bg: 'rgb(42 24 30)', accent: 'rgb(255 190 149)' },
}
type Stage = 'idea' | 'clip' | 'edit'

type Props = { project: Project; reload(): Promise<void> }

/** Video studio: idea research, template source, a three-scene editor with a 9:16 preview, an audio excerpt, MP4 render and a browser clip editor. */
export default function Video({ project, reload }: Props): ReactNode {
  const [picked, setPicked] = useState<PickedIdea | null>(null)
  const { rows, focus, clearFocus } = useVideoActivity()
  const running = rows.find(row => row.projectId === project.id && inProgress(row))
  const [templateId, setTemplateId] = useState<string | null>(running?.templateId ?? null)
  const selectedId = templateId ?? (running ? running.templateId : project.videoTemplates[0]?.id)
  const progress = rows.find(row => row.projectId === project.id && row.templateId === selectedId)
  const template = project.videoTemplates.find(t => t.id === selectedId)
  const progressBlock = useRef<HTMLDivElement>(null)
  const working = project.videoJobs.some(pending)
  // One step is open at a time: pick an idea, make the clip, then edit it.
  const ready = project.videoRenders.filter((r) => r.status === 'READY' && r.fileUrl)
  // The render the editor opens: the newest one, or one picked in the list.
  const [openId, setOpenId] = useState<string | null>(null)
  const rendered = ready.find((r) => r.id === openId) ?? ready[0] ?? null
  const [stage, setStage] = useState<Stage>(() => (running ? 'clip' : rendered ? 'edit' : project.videoTemplates.length ? 'clip' : 'idea'))
  const activeStep = useRef<HTMLButtonElement>(null)
  const previous = useRef({ stage, openId })
  // A sidebar click targets the batch even from another step, render or project.
  useLayoutEffect((): void => {
    if (focus?.projectId !== project.id) return
    setTemplateId(focus.templateId)
    setStage('clip')
    clearFocus()
    requestAnimationFrame((): void => {
      const block = progressBlock.current ?? activeStep.current
      block?.focus({ preventScroll: true })
      block?.scrollIntoView({ block: 'nearest' })
    })
  }, [focus, project.id, clearFocus])
  useEffect((): void => {
    if (stage === 'clip' && !picked && !project.videoTemplates.length && !progress) setStage('idea')
  }, [stage, picked, project.videoTemplates.length, progress])
  // Picking an idea or render near the bottom can leave the new controls above the viewport.
  useLayoutEffect((): void => {
    if (previous.current.stage === stage && previous.current.openId === openId) return
    previous.current = { stage, openId }
    const active = activeStep.current
    active?.focus({ preventScroll: true })
    if (active && active.getBoundingClientRect().top < 60) active.scrollIntoView({ block: 'start' })
  }, [stage, openId])

  if (!project.brief) return <Empty title="A brief comes first">Finish the brief to research ideas and build a video.</Empty>
  const renderedTemplate = project.videoTemplates.find((t) => t.id === rendered?.templateId)
  const steps = [
    { id: 'idea', label: 'Ideas', Icon: Lightbulb },
    { id: 'clip', label: 'Scenes', Icon: Clapperboard, disabled: !picked && !project.videoTemplates.length && !progress },
    { id: 'edit', label: 'Editor', Icon: Scissors, disabled: !rendered },
  ] as const
  /** Start a template from a saved research idea. */
  function useIdea(idea: PickedIdea): void {
    setPicked(idea)
    setStage('clip')
  }
  /** Keep a newly created MP4 selected even when an older version was open. */
  function openRender(id: string): void {
    setOpenId(id)
    setStage('edit')
  }
  return (
    <div className="cr vd">
      <ToolButtons label="Video steps" tools={steps} active={stage} onSelect={setStage} buttonRefs={{ [stage]: activeStep }} />
      {stage === 'clip' && progress ? (
        <div ref={progressBlock} className="vd-progress" tabIndex={-1}>
          <GenerationProgress row={progress} />
        </div>
      ) : working && <div className="request-line" role="progressbar" aria-label="Processing video jobs" />}
      <Activity mode={stage === 'idea' ? 'visible' : 'hidden'}>
        <Research project={project} reload={reload} onUse={useIdea} />
      </Activity>
      <Templates active={stage === 'clip'} project={project} reload={reload} picked={picked} onRendered={openRender}
        template={template} select={setTemplateId} />
      {(stage === 'edit' || (stage === 'clip' && !rendered)) && project.videoRenders.length > 0 && (
        <Renders project={project} openId={rendered?.id ?? null} onOpen={openRender} />
      )}
      {stage === 'edit' && (
        <ClipEditor
          key={project.id}
          draftKey={project.id}
          scenes={renderedTemplate?.data.scenes ?? []}
          video={rendered?.fileUrl ? { name: `${renderedTemplate?.data.name ?? 'clip'} ${rendered.id.slice(0, 8)}.mp4`, url: rendered.fileUrl } : undefined}
        />
      )}
    </div>
  )
}

type TemplateProps = Props & { active: boolean; onRendered(id: string): void }

/** Create a template from the selected idea or edit a saved version. */
function Templates({ active, project, reload, picked, onRendered, template, select }: TemplateProps & {
  picked: PickedIdea | null
  template?: VideoTemplate
  select(id: string): void
}): ReactNode {
  const [language, setLanguage] = useState(() => templateLanguage(project))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const activity = useVideoActivity()
  const preparing = activity.rows.some(row => row.projectId === project.id && row.status === 'Preparing')

  /** Request a new template and start tracking its scene jobs. */
  const create = async (): Promise<void> => {
    if (busy || !picked || preparing) return
    setBusy(true)
    setError(null)
    try {
      const source: TemplateSourceInput = { language, searchRunId: null, referenceVideoId: null, researchRunId: picked.researchRunId, ideaId: picked.ideaId }
      select((await activity.create(project, source, picked.title)).id)
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="cr vd-templates" aria-label="Clip" hidden={!active}>
      {picked && (
        <div className="vd-create">
          <h2 className="dr-h">{picked.title}</h2>
          <Field label="Template language">
            <Select value={language} onChange={setLanguage} options={LANGS.map(([value, label]) => ({ value, label }))} />
          </Field>
          <Button variant="primary" icon={<Wand2 size={16} />} busy={busy && 'Adapting… up to 90 s'} disabled={preparing} onClick={create}>
            Create clip from idea
          </Button>
        </div>
      )}
      <ErrorText>{error}</ErrorText>
      {template && (
        <>
          <div className="vd-template">
            <Select
              aria-label="Template history"
              value={template.id}
              onChange={select}
              options={project.videoTemplates.map((t) => ({ value: t.id, label: `${t.data.name} · ${t.data.language.toUpperCase()} · ${shortDateTime(t.createdAt)}` }))}
            />
            {template.briefRevisionId !== project.brief?.id && <Badge tone="warn">Older brief</Badge>}
            <details className="cr-small"><summary>Template source</summary><Source t={template} /></details>
          </div>
          {template.error && <p className="cr-small">{template.error}</p>}
          <Editor
            key={`${template.id}:${project.videoRenders.find((r) => r.templateId === template.id)?.id ?? ''}:${template.data.audio?.startSeconds ?? ''}:${template.data.scenes.map((s) => s.text).join('|')}`}
            active={active} project={project} template={template} reload={reload} onRendered={onRendered}
          />
        </>
      )}
    </section>
  )
}

/** Describe the research or reference behind the selected template. */
function Source({ t }: { t: VideoTemplate }): ReactNode {
  const d = t.data
  if (d.campaignPost) return <p className="cr-small">Content plan · {d.campaignPost.date} · {d.campaignPost.task}</p>
  if (d.inspiration)
    return (
      <p className="cr-small">
        Based on idea {d.inspiration.ideaId} “{d.inspiration.title}” from {d.inspiration.days}-day research ({d.inspiration.generationMode}). Caption: {d.caption}
      </p>
    )
  if (d.reference)
    return (
      <p className="cr-small">
        Based on{' '}
        <a href={d.reference.url} target="_blank" rel="noreferrer">
          a reference video
        </a>{' '}
        ({compact(d.reference.views)} views, first by views in a saved sample of {d.referenceSampleSize}; that is not a global trend). Caption: {d.caption}
      </p>
    )
  return <p className="cr-small">Own idea. Caption: {d.caption}</p>
}

interface Audio {
  filename: string
  duration: number | null
}

/** Edit the three timed scenes, their preview, and the shared soundtrack. */
function Editor({ active, project, template, reload, onRendered }: TemplateProps & { template: VideoTemplate }): ReactNode {
  const { track } = useVideoActivity()
  // Restore: the last saved config of this template (from a render), otherwise the template scenes.
  const last = project.videoRenders.find((r) => r.templateId === template.id)
  const [texts, setTexts] = useState(() => last?.config.texts ?? template.data.scenes.map((s) => s.text))
  const [palette, setPalette] = useState<Palette>(last?.config.palette ?? 'mint')
  // Soundtracks the video PC downloaded from the project link, newest first.
  const soundtracks = project.videoJobs.filter((j) => j.kind === 'SOUNDTRACK')
  const fetched = soundtracks.find((j) => j.status === 'READY' && j.uploadId)
  // The song and start the scene texts were matched to decide the audio; then the last render.
  const matched = template.data.audio
  const [uploadId, setUploadId] = useState<string | null>(matched?.uploadId ?? last?.uploadId ?? project.uploadId ?? fetched?.uploadId ?? null)
  const [prompts, setPrompts] = useState(() => template.data.scenes.map((s) => s.visualPrompt ?? ''))
  const clips = sceneClips(project, template)
  const readyClips = template.data.scenes.map((_, i) => project.videoJobs.find((j) => j.kind === 'CLIP' && j.templateId === template.id && j.scene === i && j.status === 'READY') ?? null)
  // The transcribed song of an upload carries its lyrics and where its chorus starts.
  const lyricsJob = project.videoJobs.find((j) => j.kind === 'LYRICS' && j.uploadId === uploadId)
  // Start where the scene texts were matched, so the words on screen are the ones sung; else at the chorus.
  const [offset, setOffset] = useState(String(matched?.startSeconds ?? last?.config.startSeconds ?? lyricsJob?.startSeconds ?? 0))
  const offsetSet = useRef(matched != null || last != null || lyricsJob?.startSeconds != null)
  const [scene, setScene] = useState(0)
  const [added, setAdded] = useState<Record<string, Audio>>({})
  const [busy, setBusy] = useState<'upload' | 'render' | 'clips' | 'soundtrack' | 'lyrics' | null>(null)
  const [error, setError] = useState<string | null>(null)

  const audios: Record<string, Audio> = {}
  if (project.uploadId) audios[project.uploadId] = { filename: `${project.filename ?? 'project audio'} (release)`, duration: project.duration }
  for (const j of soundtracks) if (j.status === 'READY' && j.uploadId) audios[j.uploadId] ??= { filename: `${j.filename ?? 'song'} (from the link)`, duration: j.audioDuration }
  for (const r of project.videoRenders) audios[r.uploadId] ??= { filename: r.filename, duration: r.audioDuration }
  Object.assign(audios, added)
  const audio = uploadId ? audios[uploadId] : null
  const soundtrack = soundtracks[0] ?? null

  // Pick the downloaded song as soon as it arrives, unless audio is already chosen.
  useEffect(() => {
    if (!uploadId && fetched?.uploadId) setUploadId(fetched.uploadId)
  }, [uploadId, fetched?.uploadId])

  // Jump to the chorus once it is known, unless a start was already chosen.
  useEffect(() => {
    if (offsetSet.current || lyricsJob?.startSeconds == null) return
    offsetSet.current = true
    setOffset(String(lyricsJob.startSeconds))
  }, [lyricsJob?.startSeconds])
  // Keep the scene draft when switching steps, but release the video player while away.
  if (!active) return null
  const lyrics = lyricsJob?.status === 'READY' ? lyricsJob.lyrics : []
  const { scenes, durationSeconds } = template.data
  const sung = sungPerScene(scenes, lyrics, Number(offset) || 0)
  const clipsPending = clips.some((c) => c && pending(c))

  const start = Number(offset)
  const missingText = texts.findIndex((t) => !t.trim())
  const problem = missingText >= 0
    ? `Add on-screen text for the ${SCENE_NAMES[missingText].toLowerCase()}.`
    : !audio
      ? soundtrack && pending(soundtrack)
        ? 'The song is still downloading from the link.'
        : 'Pick or upload a WAV or MP3.'
      : !offset.trim() || !Number.isFinite(start) || start < 0
        ? 'The offset must be 0 or more seconds.'
        : audio.duration != null && audio.duration + 0.02 < start + durationSeconds
          ? `The audio is ${audio.duration.toFixed(1)} s. Starting at ${start} s requires ${(start + durationSeconds).toFixed(1)} s.`
          : clipsPending
            ? 'The scene clips are still generating on the video PC.'
            : readyClips.some((c) => !c)
              ? 'Every scene needs a generated clip before the MP4.'
              : null

  /** Select the new soundtrack when the upload succeeds. */
  const upload = async (file: File): Promise<void> => {
    setBusy('upload')
    setError(null)
    try {
      const u = await getApiClient().uploadAudio(file)
      setAdded((a) => ({ ...a, [u.uploadId]: { filename: u.filename, duration: u.duration } }))
      setUploadId(u.uploadId)
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(null)
    }
  }
  /** Queue the requested scene clips and track their job statuses. */
  const generate = async (indices: number[]): Promise<void> => {
    if (busy || indices.some((i) => !prompts[i]?.trim())) return
    setBusy('clips')
    setError(null)
    try {
      await getApiClient().generateSceneClips(project.id, template.id, prompts, indices)
      track(queued(project.id, template))
    } catch (e) {
      setError(errorText(e))
    } finally {
      await reload()
      setBusy(null)
    }
  }
  /** Align the scene text and prompts with the selected part of the song. */
  const matchLyrics = async (): Promise<void> => {
    if (busy || !uploadId) return
    setBusy('lyrics')
    setError(null)
    try {
      await getApiClient().matchClipsToLyrics(project.id, template.id, uploadId, start)
      track(queued(project.id, template))
    } catch (e) {
      setError(errorText(e))
    } finally {
      await reload()
      setBusy(null)
    }
  }
  /** Request a soundtrack from the release link and refresh the job list. */
  const fetchSong = async (): Promise<void> => {
    setBusy('soundtrack')
    setError(null)
    try {
      await getApiClient().fetchSoundtrack(project.id)
    } catch (e) {
      setError(errorText(e))
    } finally {
      await reload()
      setBusy(null)
    }
  }
  /** Open the MP4 after the project has refreshed, including failures in history. */
  const render = async (): Promise<void> => {
    if (busy || problem || !uploadId) return
    setBusy('render')
    setError(null)
    try {
      const result = await getApiClient().renderVideo(project.id, template.id, uploadId, texts, start, palette)
      await reload()
      onRendered(result.id)
    } catch (e) {
      setError(errorText(e))
      await reload()
    } finally {
      setBusy(null)
    }
  }

  const p = PALETTES[palette]
  const job = clips[scene]
  const preview = readyClips[scene]
  const generating = job && pending(job)
  return (
    <div className="vd-editor">
      <div className="vd-scenes" role="group" aria-label="Preview scene">
        {scenes.map(({ startSecond, endSecond }, i) => (
          <button key={i} type="button" aria-pressed={scene === i} onClick={(): void => setScene(i)}>
            <strong>{SCENE_NAMES[i]}</strong>
            <span>{startSecond}–{endSecond} s</span>
            {clips[i] ? <Badge status={clips[i].status} /> : <Badge>No clip</Badge>}
            {clips[i] && pending(clips[i]) && <span className="request-line" aria-hidden />}
          </button>
        ))}
      </div>
      <div className="vd-workspace">
        <figure className="vd-preview" style={{ background: p.bg, color: p.accent }} aria-label={`${SCENE_NAMES[scene]} preview, 9:16`}>
          {preview?.fileUrl && <video key={preview.id} className="vd-clip" src={preview.fileUrl} muted loop autoPlay playsInline aria-hidden />}
          <p className="vd-text"><span>{texts[scene] || '…'}</span></p>
          <span className="vd-bars" aria-hidden>
            {Array.from({ length: 28 }, (_, i) => (
              <i key={i} style={{ height: `${20 + ((i * 37) % 60)}%` }} />
            ))}
          </span>
          <figcaption>
            <b>{project.title}</b>
            <span>{project.artist}</span>
          </figcaption>
        </figure>
        <div className="vd-fields" key={scene}>
          <Field label={<>On-screen text <span className="vd-count">{texts[scene].length}/120</span></>}>
            <textarea rows={2} maxLength={120} value={texts[scene]}
              onChange={(e): void => setTexts(texts.map((text, i) => i === scene ? e.target.value : text))} />
          </Field>
          {sung[scene] ? <small className="vd-sung">♪ {sung[scene]}</small> : <small className="cr-small">{scenes[scene].direction}</small>}
          <Field label="Video prompt · English">
            <textarea
              aria-label={`Video prompt, scene ${scene + 1}`}
              placeholder="Describe the shot, movement and lighting"
              rows={5}
              maxLength={1000}
              value={prompts[scene]}
              onChange={(e): void => setPrompts(prompts.map((prompt, i) => i === scene ? e.target.value : prompt))}
            />
          </Field>
          {job?.status === 'FAILED' && <ErrorText>{job.error}</ErrorText>}
          <div className="vd-generate">
            <Button icon={<RefreshCw size={14} />} disabled={!!busy || !prompts[scene]?.trim() || !!generating} onClick={(): Promise<void> => generate([scene])}>
              {preview ? 'Regenerate clip' : 'Generate clip'}
            </Button>
            <Button icon={<Film size={14} />} busy={busy === 'clips' && 'Queuing…'} disabled={!!busy || clipsPending || prompts.some((x) => !x.trim())} onClick={(): Promise<void> => generate(scenes.map((_, i) => i))}>
              Generate all clips
            </Button>
          </div>
          <p className="cr-small">Each scene takes a few minutes to generate.</p>
        </div>
      </div>
      <div className="vd-settings">
        <fieldset className="vd-seg vd-pal">
          <legend>Palette</legend>
          {(Object.keys(PALETTES) as Palette[]).map((k) => (
            <label key={k} style={{ '--bg': PALETTES[k].bg, '--ac': PALETTES[k].accent } as CSSProperties}>
              <input type="radio" name={`pal-${template.id}`} checked={palette === k} onChange={() => setPalette(k)} />
              <i aria-hidden /> {PALETTES[k].name}
            </label>
          ))}
        </fieldset>
        <div className="vd-audio">
          <Field label="Soundtrack">
            <Select
              value={uploadId ?? ''}
              onChange={setUploadId}
              placeholder="Choose audio…"
              options={Object.entries(audios).map(([id, a]) => ({ value: id, label: `${a.filename} · ${a.duration == null ? 'length unknown' : `${a.duration.toFixed(1)} s`}` }))}
            />
          </Field>
          <Field narrow label="Start (s)">
            <input type="number" min={0} step={0.5} value={offset} onChange={(e) => ((offsetSet.current = true), setOffset(e.target.value))} />
          </Field>
        </div>
        <div className="cr-run">
          <label className="btn-ghost cr-btn vd-file">
            <UploadIcon size={14} /> {busy === 'upload' ? 'Uploading…' : 'Upload WAV/MP3'}
            <input type="file" accept=".wav,.mp3,audio/wav,audio/mpeg" disabled={!!busy} onChange={(e) => (e.target.files?.[0] && upload(e.target.files[0]), (e.target.value = ''))} />
          </label>
          {project.sourceUrl && soundtrack && pending(soundtrack) && <span className="cr-small">Downloading the song from the link...</span>}
          {/* Offer a download only when no song came from the link: never run, or the last try failed. */}
          {project.sourceUrl && !fetched && !(soundtrack && pending(soundtrack)) && (
            <Button variant="ghost" icon={<RefreshCw size={13} />} busy={busy === 'soundtrack' && 'Queuing...'} disabled={!!busy} onClick={fetchSong}>
              {soundtrack?.status === 'FAILED' ? 'Try the download again' : 'Download the song from the link'}
            </Button>
          )}
          {soundtrack?.status === 'FAILED' && <small className="err">{soundtrack.error}</small>}
          {lyricsJob && pending(lyricsJob) && <span className="cr-small">Transcribing the lyrics on the video PC...</span>}
          {lyricsJob?.status === 'FAILED' && <small className="err">{lyricsJob.error}</small>}
        </div>
        {lyrics.length > 0 && (
          <div className="dr-bar vd-lyrics-bar">
            <span className="cr-small">
              {sung.some(Boolean) ? 'Use these lyrics as scene text and generate matching clips.' : 'No lyrics here. Try a different start time.'}
            </span>
            <Button variant="primary" icon={<Music size={14} />} busy={busy === 'lyrics' && 'Writing prompts...'} disabled={!!busy || !sung.some(Boolean) || clipsPending} onClick={matchLyrics}>
              Match clips to lyrics
            </Button>
          </div>
        )}
      </div>
      <ErrorText>{error}</ErrorText>
      <div className="vd-export">
        <div>
          <strong>{template.data.durationSeconds} s · {template.data.width} × {template.data.height}</strong>
          <p className={problem ? 'pl-missing' : 'cr-small'}>{problem ?? 'Your changes will be saved as a new MP4.'}</p>
        </div>
        <Button variant="primary" className="vd-render" icon={<Clapperboard size={18} />} busy={busy === 'render' && 'Rendering… up to 150 s'} disabled={!!busy || !!problem} onClick={render}>
          Create MP4
        </Button>
      </div>
    </div>
  )
}

/** Keep previous exports accessible without loading all their players above the editor. */
function Renders({ project, openId, onOpen }: { project: Project; openId: string | null; onOpen(id: string): void }): ReactNode {
  const [expanded, setExpanded] = useState(false)
  const selected = project.videoRenders.find((r) => r.id === openId)
  return (
    <div className="vd-history">
      <button className="vd-history-toggle" type="button" aria-expanded={expanded} onClick={(): void => setExpanded(!expanded)}>
        <History size={17} aria-hidden />
        <strong>Renders ({project.videoRenders.length})</strong>
        {selected && <span className="cr-small">{PALETTES[selected.config.palette].name} · {shortDateTime(selected.createdAt)}</span>}
        <ChevronDown size={16} aria-hidden />
      </button>
      {expanded && (
        <ul className="vd-renders">
          {project.videoRenders.map((r) => (
            <li key={r.id}>
              {r.status === 'READY' && r.fileUrl && <video className="vd-player" src={r.fileUrl} controls playsInline preload="metadata" />}
              <div>
                <div className="cr-run">
                  <Badge status={r.status} />
                  <span className="cr-small">{shortDateTime(r.createdAt)} · {PALETTES[r.config.palette].name}</span>
                </div>
                <strong>{project.videoTemplates.find((t) => t.id === r.templateId)?.data.name}</strong>
                <p>{r.config.texts.join(' / ')}</p>
                <p className="cr-small">{r.filename} · from {r.config.startSeconds} s</p>
                {r.status === 'READY' && r.fileUrl ? (
                  <div className="cr-run">
                    <Button icon={<Scissors size={14} />} disabled={r.id === openId} onClick={(): void => {
                      setExpanded(false)
                      onOpen(r.id)
                    }}>
                      {r.id === openId ? 'Selected' : 'Open in editor'}
                    </Button>
                    <a className="btn-ghost cr-btn" href={r.fileUrl} download><Download size={14} /> Download MP4</a>
                  </div>
                ) : r.status === 'FAILED' ? (
                  <ErrorText>{r.error || 'Render failed.'}</ErrorText>
                ) : (
                  <p className="cr-small">Rendering… Reload the page later to see the result.</p>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
