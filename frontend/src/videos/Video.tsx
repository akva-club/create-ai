import { useEffect, useState, type CSSProperties } from 'react'
import { Clapperboard, Film, Music, RefreshCw, Upload as UploadIcon, Wand2 } from 'lucide-react'
import { getApiClient, type Palette, type ReferenceOptions, type TemplateSource } from '../api/client'
import type { LyricLine, Project, VideoJob, VideoTemplate } from '../api/types'
import { compact } from '../common/format'
import { errorText } from '../api/errors'
import { Badge, Empty, Button, ErrorText, Field, Section, Select } from '../common/ui'
import ClipEditor from './ClipEditor'
import Research, { LANGS, when, type PickedIdea } from '../research/Research'

const CLIP = 15
const POLL_MS = 5000
const pending = (j: VideoJob) => j.status === 'QUEUED' || j.status === 'RUNNING'
// Scene windows in seconds, as the server defines them.
const SCENE_SPANS: [number, number][] = [[0, 3], [3, 11], [11, 15]]

/** The lyrics sung during each scene when the clip starts at `start`. */
function sungPerScene(lines: LyricLine[], start: number): string[] {
  return SCENE_SPANS.map(([from, to]) => lines.filter((l) => l.start < start + to && l.end > start + from).map((l) => l.text).join(' / '))
}
// Background/accent pairs from the spec (RGB), the same as in the renderer.
const PALETTES: Record<Palette, { name: string; bg: string; accent: string }> = {
  mint: { name: 'Mint', bg: 'rgb(13 30 30)', accent: 'rgb(163 243 197)' },
  violet: { name: 'Violet', bg: 'rgb(27 21 47)', accent: 'rgb(207 183 255)' },
  sunset: { name: 'Sunset', bg: 'rgb(42 24 30)', accent: 'rgb(255 190 149)' },
}
const SCENE_LABEL = ['0–3 s · hook', '3–11 s · development', '11–15 s · question']

type Props = { project: Project; reload(): Promise<void> }

/** Video studio: idea research, template source, a three-scene editor with a 9:16 preview, an audio excerpt, MP4 render and a browser clip editor. */
export default function Video({ project, reload }: Props) {
  const [picked, setPicked] = useState<PickedIdea | null>(null)
  // The video PC works through the queue in the background; refresh while it has work.
  const working = project.videoJobs.some(pending)
  useEffect(() => {
    if (!working) return
    const timer = window.setInterval(() => void reload(), POLL_MS)
    return () => window.clearInterval(timer)
  }, [working, reload])
  if (!project.brief) return <Empty title="A brief comes first">Finish the brief to research ideas and build a video.</Empty>
  return (
    <div className="cr">
      {project.brief.actions?.video && <p>{project.brief.actions.video}</p>}
      <Research project={project} reload={reload} onUse={setPicked} />
      <Templates project={project} reload={reload} picked={picked} />
      {!!project.videoRenders.length && <Renders project={project} />}
      <ClipEditor key={project.id} draftKey={project.id} scenes={project.videoTemplates[0]?.data.scenes ?? []} />
    </div>
  )
}

type Base = 'idea' | 'reference' | 'own'

function Templates({ project, reload, picked }: Props & { picked: PickedIdea | null }) {
  const [base, setBase] = useState<Base>('own')
  const [refs, setRefs] = useState<ReferenceOptions | null>(null)
  const [refId, setRefId] = useState<string | null>(null)
  const languageName = project.brief?.languages[0]?.toLowerCase()
  const [language, setLanguage] = useState<string>(LANGS.find(([code, label]) => code === languageName || label.toLowerCase() === languageName)?.[0] ?? 'en')
  const [templateId, setTemplateId] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const latestSearch = project.searches[0]?.id ?? null
  const studio = getApiClient().video

  // References are read from the DB (no HTTP); by default, the first one known by views.
  useEffect(() => {
    let alive = true
    studio.videoReferenceOptions(project.id, null).then(
      (o) => {
        if (!alive) return
        setRefs(o)
        setRefId(o.videos[0]?.providerVideoId ?? null)
      },
      (e) => alive && setError(errorText(e)),
    )
    return () => void (alive = false)
  }, [project.id, latestSearch])

  useEffect(() => {
    if (picked) setBase('idea')
  }, [picked])

  const template = project.videoTemplates.find((t) => t.id === templateId) ?? project.videoTemplates[0] ?? null
  // Two sources are never sent at once.
  const source = (): TemplateSource =>
    base === 'idea' && picked
      ? { language, searchRunId: null, referenceVideoId: null, researchRunId: picked.researchRunId, ideaId: picked.ideaId }
      : base === 'reference' && refId
        ? { language, searchRunId: refs?.searchRunId ?? null, referenceVideoId: refId, researchRunId: null, ideaId: null }
        : { language, searchRunId: null, referenceVideoId: null, researchRunId: null, ideaId: null }
  const blocked = (base === 'idea' && !picked) || (base === 'reference' && !refId)

  const create = async () => {
    if (busy || blocked) return
    setBusy(true)
    setError(null)
    try {
      setTemplateId((await studio.createVideoTemplate(project.id, source())).id)
    } catch (e) {
      setError(errorText(e))
    } finally {
      await reload()
      setBusy(false)
    }
  }

  return (
    <Section title="Template" className="cr dr">
      {(picked || !!refs?.videos.length) && <fieldset className="vd-seg vd-base">
        <legend>Start from</legend>
        {picked && <label>
          <input type="radio" name="base" checked={base === 'idea'} onChange={() => setBase('idea')} /> {picked.title}
        </label>}
        {!!refs?.videos.length && <label>
          <input type="radio" name="base" checked={base === 'reference'} onChange={() => setBase('reference')} /> Saved video
        </label>}
        <label>
          <input type="radio" name="base" checked={base === 'own'} onChange={() => setBase('own')} /> My brief
        </label>
      </fieldset>}
      {base === 'reference' && refs && refs.videos.length > 0 && (
        <Field label="Reference video">
          <Select
            value={refId ?? ''}
            onChange={setRefId}
            options={refs.videos.map((v) => ({ value: v.providerVideoId, label: `${compact(v.views)} views · ${v.caption.slice(0, 70)}` }))}
          />
        </Field>
      )}
      <div className="dr-bar">
        <Field narrow label="Template language">
          <Select value={language} onChange={setLanguage} options={LANGS.map(([value, label]) => ({ value, label }))} />
        </Field>
        <Button variant="primary" icon={<Wand2 size={14} />} busy={busy && 'Adapting… up to 90 s'} disabled={blocked} onClick={create}>
          Create video template
        </Button>
      </div>
      <ErrorText>{error}</ErrorText>
      {template && (
        <>
          <div className="cr-run">
            <Select
              aria-label="Template history"
              value={template.id}
              onChange={setTemplateId}
              options={project.videoTemplates.map((t, i) => ({ value: t.id, label: `${i ? 'Previous version · ' : ''}${when(t.createdAt)} · ${t.data.name} · ${t.data.language}` }))}
            />
            {template.briefRevisionId !== project.brief?.id && <Badge tone="warn">Older brief</Badge>}
          </div>
          {template.error && <p className="cr-small">{template.error}</p>}
          <details><summary>Template source</summary><Source t={template} /></details>
          <Editor key={`${template.id}:${project.videoRenders.find((r) => r.templateId === template.id)?.id ?? ''}:${template.data.audio?.startSeconds ?? ''}:${template.data.scenes.map((s) => s.text).join('|')}`} project={project} template={template} reload={reload} />
        </>
      )}
    </Section>
  )
}

function Source({ t }: { t: VideoTemplate }) {
  const d = t.data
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

function Editor({ project, template, reload }: Props & { template: VideoTemplate }) {
  // Restore: the last saved config of this template (from a render), otherwise the template scenes.
  const last = project.videoRenders.find((r) => r.templateId === template.id)
  const [texts, setTexts] = useState(() => last?.config.texts ?? template.data.scenes.map((s) => s.text))
  const [palette, setPalette] = useState<Palette>(last?.config.palette ?? 'mint')
  // Soundtracks the video PC downloaded from the project link, newest first.
  const soundtracks = project.videoJobs.filter((j) => j.kind === 'SOUNDTRACK')
  const fetched = soundtracks.find((j) => j.status === 'READY' && j.uploadId)
  const [uploadId, setUploadId] = useState<string | null>(last?.uploadId ?? project.uploadId ?? fetched?.uploadId ?? null)
  const [prompts, setPrompts] = useState(() => template.data.scenes.map((s) => s.visualPrompt ?? ''))
  const clips = template.data.scenes.map((_, i) => project.videoJobs.find((j) => j.kind === 'CLIP' && j.templateId === template.id && j.scene === i) ?? null)
  const readyClips = template.data.scenes.map((_, i) => project.videoJobs.find((j) => j.kind === 'CLIP' && j.templateId === template.id && j.scene === i && j.status === 'READY') ?? null)
  const matched = template.data.audio
  // Start where the scenes were matched, else at the downloaded song's chorus.
  const [offset, setOffset] = useState(String(last?.config.startSeconds ?? matched?.startSeconds ?? fetched?.startSeconds ?? 0))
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

  // Pick the downloaded song as soon as it arrives, unless audio is already chosen, and start at its chorus.
  useEffect(() => {
    if (uploadId || !fetched?.uploadId) return
    setUploadId(fetched.uploadId)
    if (!last && !matched && fetched.startSeconds != null) setOffset(String(fetched.startSeconds))
  }, [uploadId, fetched?.uploadId, fetched?.startSeconds, last, matched])

  // Lyrics the video PC transcribed for the chosen song, newest first.
  const lyricsJob = project.videoJobs.find((j) => j.kind === 'LYRICS' && j.uploadId === uploadId) ?? null
  const lyrics = lyricsJob?.status === 'READY' ? lyricsJob.lyrics : []
  const sung = sungPerScene(lyrics, Number(offset) || 0)
  const clipsPending = clips.some((c) => c && pending(c))

  const start = Number(offset)
  const problem = texts.some((t) => !t.trim())
    ? 'Every scene needs text.'
    : !audio
      ? soundtrack && pending(soundtrack)
        ? 'The song is still downloading from the link.'
        : 'Pick or upload a WAV or MP3.'
      : !offset.trim() || !Number.isFinite(start) || start < 0
        ? 'The offset must be 0 or more seconds.'
        : audio.duration != null && audio.duration + 0.02 < start + CLIP
          ? `The audio is ${audio.duration.toFixed(1)} s; a ${CLIP} s clip from ${start} s needs ${(start + CLIP).toFixed(1)} s.`
          : clipsPending
            ? 'The scene clips are still generating on the video PC.'
            : readyClips.some((c) => !c)
              ? 'Every scene needs a generated clip before the MP4.'
              : null

  const upload = async (file: File) => {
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
  const generate = async (scenes: number[]) => {
    if (busy || scenes.some((i) => !prompts[i]?.trim())) return
    setBusy('clips')
    setError(null)
    try {
      await getApiClient().video.generateSceneClips(project.id, template.id, prompts, scenes)
    } catch (e) {
      setError(errorText(e))
    } finally {
      await reload()
      setBusy(null)
    }
  }
  const matchLyrics = async () => {
    if (busy || !uploadId) return
    setBusy('lyrics')
    setError(null)
    try {
      await getApiClient().video.matchClipsToLyrics(project.id, template.id, uploadId, start)
    } catch (e) {
      setError(errorText(e))
    } finally {
      await reload()
      setBusy(null)
    }
  }
  const fetchSong = async () => {
    setBusy('soundtrack')
    setError(null)
    try {
      await getApiClient().video.fetchSoundtrack(project.id)
    } catch (e) {
      setError(errorText(e))
    } finally {
      await reload()
      setBusy(null)
    }
  }
  const render = async () => {
    if (busy || problem || !uploadId) return
    setBusy('render')
    setError(null)
    try {
      await getApiClient().video.renderVideo(project.id, template.id, uploadId, texts, start, palette)
    } catch (e) {
      setError(errorText(e))
    } finally {
      await reload()
      setBusy(null)
    }
  }

  const p = PALETTES[palette]
  return (
    <div className="vd-editor">
      <div className="vd-fields">
        {texts.map((t, i) => (
          <Field key={i} label={`${SCENE_LABEL[i]} · ${t.length}/120`}>
            <input value={t} maxLength={120} onFocus={() => setScene(i)} onChange={(e) => setTexts(texts.map((x, j) => (j === i ? e.target.value : x)))} />
            {sung[i] ? <small className="vd-sung">♪ {sung[i]}</small> : <small className="cr-small">{template.data.scenes[i]?.direction}</small>}
            <textarea
              className="vd-prompt"
              aria-label={`Video prompt, scene ${i + 1}`}
              placeholder="Describe the shot for the video model, in English"
              rows={4}
              maxLength={1000}
              value={prompts[i] ?? ''}
              onFocus={() => setScene(i)}
              onChange={(e) => setPrompts(prompts.map((x, j) => (j === i ? e.target.value : x)))}
            />
            <span className="vd-clip-row">
              {clips[i] ? <Badge status={clips[i]!.status} /> : <Badge>No clip</Badge>}
              {clips[i]?.status === 'FAILED' && <small className="err">{clips[i]!.error}</small>}
              <Button variant="ghost" icon={<RefreshCw size={13} />} disabled={!!busy || !prompts[i]?.trim() || (!!clips[i] && pending(clips[i]!))} onClick={() => generate([i])}>
                {readyClips[i] ? 'Regenerate clip' : 'Generate clip'}
              </Button>
            </span>
          </Field>
        ))}
        <div className="dr-bar">
          <span className="cr-small">Clips render on the video PC with LTX-Video, a few minutes each. When every scene has a clip, the MP4 plays them behind the text.</span>
          <Button icon={<Film size={14} />} busy={busy === 'clips' && 'Queuing...'} disabled={!!busy || prompts.some((x) => !x.trim())} onClick={() => generate([0, 1, 2])}>
            Generate all clips
          </Button>
        </div>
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
          <Field narrow label="Clip starts at, s">
            <input type="number" min={0} step={0.5} value={offset} onChange={(e) => setOffset(e.target.value)} />
          </Field>
        </div>
        {lyrics.length > 0 && (
          <div className="dr-bar vd-lyrics-bar">
            <span className="cr-small">
              {sung.some(Boolean) ? 'The lines sung from this start are shown under each scene. Matching puts them on screen and writes clips that show them.' : 'Nothing is sung in these 15 seconds; change the start.'}
            </span>
            <Button variant="primary" icon={<Music size={14} />} busy={busy === 'lyrics' && 'Writing prompts...'} disabled={!!busy || !sung.some(Boolean) || clipsPending} onClick={matchLyrics}>
              Match clips to the lyrics
            </Button>
          </div>
        )}
        {problem && <p className="pl-missing">{problem}</p>}
        <ErrorText>{error}</ErrorText>
        <div className="dr-bar">
          <span className="cr-small">Preview changes never render. A new palette does not change MP4 files already made.</span>
          <Button variant="primary" className="vd-render" icon={<Clapperboard size={18} />} busy={busy === 'render' && 'Rendering… up to 150 s'} disabled={!!busy || !!problem} onClick={render}>
            Create MP4
          </Button>
        </div>
      </div>

      <figure className="vd-preview" style={{ background: p.bg, color: p.accent }} aria-label="Preview, 9:16">
        {readyClips[scene]?.fileUrl && <video key={readyClips[scene]!.id} className="vd-clip" src={readyClips[scene]!.fileUrl!} muted loop autoPlay playsInline aria-hidden />}
        <span className="vd-time">{SCENE_LABEL[scene].split(' · ')[0]}</span>
        <p className="vd-text">{texts[scene] || '…'}</p>
        <span className="vd-bars" aria-hidden>
          {Array.from({ length: 12 }, (_, i) => (
            <i key={i} style={{ height: `${20 + ((i * 37) % 60)}%` }} />
          ))}
        </span>
        <figcaption>
          <b>{project.title}</b>
          <span>{project.artist}</span>
        </figcaption>
        <span className="vd-scenes" role="group" aria-label="Preview scene">
          {texts.map((_, i) => (
            <button key={i} type="button" aria-pressed={scene === i} aria-label={`Scene ${i + 1}`} onClick={() => setScene(i)} />
          ))}
        </span>
      </figure>
    </div>
  )
}

function Renders({ project }: { project: Project }) {
  const name = (id: string) => project.videoTemplates.find((t) => t.id === id)?.data.name ?? 'template'
  return (
    <Section title="Renders" className="cr dr">
      {project.videoRenders.length === 0 ? (
        <Empty title="No renders yet">Create an MP4 from the editor above.</Empty>
      ) : (
        <ul className="vd-renders">
          {project.videoRenders.map((r, i) => (
            <li key={r.id} className="cr-card">
              <p className="cr-run">
                <Badge status={r.status} />
                {i > 0 && <Badge>Previous version</Badge>}
                <span className="cr-small">
                  {when(r.createdAt)} · {name(r.templateId)} · {PALETTES[r.config.palette]?.name ?? r.config.palette} · from {r.config.startSeconds} s · {r.filename}
                </span>
              </p>
              <p className="cr-small">{r.config.texts.join(' / ')}</p>
              {r.status === 'READY' && r.fileUrl ? (
                <video className="vd-player" src={r.fileUrl} controls playsInline preload="metadata" />
              ) : r.status === 'FAILED' ? (
                <p className="err">{r.error || 'Render failed.'}</p>
              ) : (
                <p className="cr-small">Rendering; reload the page later to see the result.</p>
              )}
            </li>
          ))}
        </ul>
      )}
    </Section>
  )
}
