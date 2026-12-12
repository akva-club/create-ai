import { useEffect, useState, type CSSProperties } from 'react'
import { Clapperboard, Upload as UploadIcon, Wand2 } from 'lucide-react'
import { getProjectApi, type Palette, type ReferenceOptions, type TemplateSource } from '../api/client'
import type { Project, VideoTemplate } from '../api/types'
import { compact } from '../lib/format'
import { errorText } from '../api/errors'
import { Badge, Empty, MockTag } from '../ui'
import Research, { LANGS, when, type PickedIdea } from './Research'

const CLIP = 15
// Background/accent pairs from the spec (RGB), the same as the renderer uses.
const PALETTES: Record<Palette, { name: string; bg: string; accent: string }> = {
  mint: { name: 'Mint', bg: 'rgb(13 30 30)', accent: 'rgb(163 243 197)' },
  violet: { name: 'Violet', bg: 'rgb(27 21 47)', accent: 'rgb(207 183 255)' },
  sunset: { name: 'Sunset', bg: 'rgb(42 24 30)', accent: 'rgb(255 190 149)' },
}
const SCENE_LABEL = ['0–3 s · hook', '3–11 s · development', '11–15 s · question']

type Props = { project: Project; reload(): Promise<void> }

/** Video studio: idea research, template base, a three-scene editor with a 9:16 preview, an audio excerpt and the MP4 render. */
export default function Video({ project, reload }: Props) {
  const [picked, setPicked] = useState<PickedIdea | null>(null)
  if (!project.brief) return <Empty title="A brief comes first">Finish the brief to research ideas and build a video.</Empty>
  return (
    <div className="cr">
      <Research project={project} reload={reload} onUse={setPicked} />
      {getProjectApi().video ? (
        <>
          <Templates project={project} reload={reload} picked={picked} />
          <Renders project={project} />
        </>
      ) : (
        <Empty title="Video templates are not available yet">The backend does not offer video templates and renders yet; they work in mock mode only.</Empty>
      )}
    </div>
  )
}

type Base = 'idea' | 'reference' | 'own'

function Templates({ project, reload, picked }: Props & { picked: PickedIdea | null }) {
  const [base, setBase] = useState<Base>('own')
  const [refs, setRefs] = useState<ReferenceOptions | null>(null)
  const [refId, setRefId] = useState<string | null>(null)
  const [language, setLanguage] = useState('uk')
  const [templateId, setTemplateId] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const latestSearch = project.searches[0]?.id ?? null
  const studio = getProjectApi().video!

  // References come from saved searches (no provider call); the default is the most viewed one.
  useEffect(() => {
    let alive = true
    studio.videoReferenceOptions(project.id, null).then(
      (o) => {
        if (!alive) return
        setRefs(o)
        setRefId(o.videos[0]?.providerVideoId ?? null)
        if (o.videos.length) setBase((b) => (b === 'own' ? 'reference' : b))
      },
      (e) => alive && setError(errorText(e)),
    )
    return () => void (alive = false)
  }, [project.id, latestSearch])

  useEffect(() => {
    if (picked) setBase('idea')
  }, [picked])

  const template = project.videoTemplates.find((t) => t.id === templateId) ?? project.videoTemplates[0] ?? null
  // Never send two bases at once.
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
    <section className="cr dr" aria-label="Video template">
      <h2 className="dr-h">Template</h2>
      <fieldset className="vd-seg vd-base">
        <legend>Base</legend>
        <label>
          <input type="radio" name="base" checked={base === 'idea'} onChange={() => setBase('idea')} /> Research idea{picked ? `: ${picked.ideaId} “${picked.title}”` : ' (press Use idea above)'}
        </label>
        <label>
          <input type="radio" name="base" checked={base === 'reference'} disabled={!refs?.videos.length} onChange={() => setBase('reference')} /> Reference from the latest search
          {refs && ` (${refs.rankedSampleSize} of ${refs.sampleSize} ranked by views)`}
        </label>
        <label>
          <input type="radio" name="base" checked={base === 'own'} onChange={() => setBase('own')} /> Own idea
        </label>
      </fieldset>
      {base === 'reference' && refs && refs.videos.length > 0 && (
        <label className="vd-field">
          <span>Reference video</span>
          <select value={refId ?? ''} onChange={(e) => setRefId(e.target.value)}>
            {refs.videos.map((v) => (
              <option key={v.providerVideoId} value={v.providerVideoId}>
                {compact(v.views)} views · {v.caption.slice(0, 70)}
              </option>
            ))}
          </select>
        </label>
      )}
      <div className="dr-bar">
        <label className="vd-field vd-narrow">
          <span>Template language</span>
          <select value={language} onChange={(e) => setLanguage(e.target.value)}>
            {LANGS.map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
        </label>
        <span className="cr-small">The local model sees the brief and the text of the base, never its frames or sound. 0 credits.</span>
        <button type="button" className="btn-primary cr-btn" disabled={busy || blocked} onClick={create}>
          <Wand2 size={14} /> {busy ? 'Adapting… up to a minute' : 'Adapt with the local LLM'}
        </button>
      </div>
      {error && (
        <p className="err" role="alert">
          {error}
        </p>
      )}
      {!template ? (
        <Empty title="No template yet">Pick a base and adapt it.</Empty>
      ) : (
        <>
          <div className="cr-run">
            <label>
              <span className="sr-only">Template history</span>
              <select value={template.id} onChange={(e) => setTemplateId(e.target.value)}>
                {project.videoTemplates.map((t, i) => (
                  <option key={t.id} value={t.id}>
                    {i ? 'Previous version · ' : ''}
                    {when(t.createdAt)} · {t.data.name} · {t.data.language}
                  </option>
                ))}
              </select>
            </label>
            <Badge status={template.generationMode} />
            {template.model && <span className="cr-small">{template.model}</span>}
            {getProjectApi().mode === 'mock' && <MockTag />}
            {template.briefRevisionId !== project.brief?.id && <Badge tone="warn">Older brief</Badge>}
          </div>
          {template.error && <p className="cr-small">{template.error}</p>}
          <Source t={template} />
          <Editor key={`${template.id}:${project.videoRenders.find((r) => r.templateId === template.id)?.id ?? ''}`} project={project} template={template} reload={reload} />
        </>
      )}
    </section>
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
  // Restore the template's last saved render configuration, else its scenes.
  const last = project.videoRenders.find((r) => r.templateId === template.id)
  const [texts, setTexts] = useState(() => last?.config.texts ?? template.data.scenes.map((s) => s.text))
  const [palette, setPalette] = useState<Palette>(last?.config.palette ?? 'mint')
  const [uploadId, setUploadId] = useState<string | null>(last?.uploadId ?? project.uploadId)
  const [offset, setOffset] = useState(String(last?.config.startSeconds ?? 0))
  const [scene, setScene] = useState(0)
  const [added, setAdded] = useState<Record<string, Audio>>({})
  const [busy, setBusy] = useState<'upload' | 'render' | null>(null)
  const [error, setError] = useState<string | null>(null)

  const audios: Record<string, Audio> = {}
  if (project.uploadId) audios[project.uploadId] = { filename: `${project.filename ?? 'project audio'} (release)`, duration: project.duration }
  for (const r of project.videoRenders) audios[r.uploadId] ??= { filename: r.filename, duration: r.audioDuration }
  Object.assign(audios, added)
  const audio = uploadId ? audios[uploadId] : null

  const start = Number(offset)
  const problem = texts.some((t) => !t.trim())
    ? 'Every scene needs text.'
    : !audio
      ? project.sourceUrl && !project.uploadId
        ? 'The release is a link; upload a WAV or MP3 for the soundtrack.'
        : 'Pick or upload a WAV or MP3.'
      : !offset.trim() || !Number.isFinite(start) || start < 0
        ? 'The offset must be 0 or more seconds.'
        : audio.duration == null
          ? null
          : audio.duration + 0.02 < start + CLIP
            ? `The audio is ${audio.duration.toFixed(1)} s; a ${CLIP} s clip from ${start} s needs ${(start + CLIP).toFixed(1)} s.`
            : null

  const upload = async (file: File) => {
    setBusy('upload')
    setError(null)
    try {
      const u = await getProjectApi().uploadAudio(file)
      setAdded((a) => ({ ...a, [u.uploadId]: { filename: u.filename, duration: u.duration } }))
      setUploadId(u.uploadId)
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(null)
    }
  }
  const render = async () => {
    if (busy || problem || !uploadId) return
    setBusy('render')
    setError(null)
    try {
      await getProjectApi().video!.renderVideo(project.id, template.id, uploadId, texts, start, palette)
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
          <label key={i} className="vd-field">
            <span>
              {SCENE_LABEL[i]} · {t.length}/120
            </span>
            <input value={t} maxLength={120} onFocus={() => setScene(i)} onChange={(e) => setTexts(texts.map((x, j) => (j === i ? e.target.value : x)))} />
            <small className="cr-small">{template.data.scenes[i]?.direction}</small>
          </label>
        ))}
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
          <label className="vd-field">
            <span>Soundtrack</span>
            <select value={uploadId ?? ''} onChange={(e) => setUploadId(e.target.value || null)}>
              <option value="">Choose audio…</option>
              {Object.entries(audios).map(([id, a]) => (
                <option key={id} value={id}>
                  {a.filename} · {a.duration == null ? 'length unknown' : `${a.duration.toFixed(1)} s`}
                </option>
              ))}
            </select>
          </label>
          <label className="btn-ghost cr-btn vd-file">
            <UploadIcon size={14} /> {busy === 'upload' ? 'Uploading…' : 'Upload WAV/MP3'}
            <input type="file" accept=".wav,.mp3,audio/wav,audio/mpeg" disabled={!!busy} onChange={(e) => (e.target.files?.[0] && upload(e.target.files[0]), (e.target.value = ''))} />
          </label>
          <label className="vd-field vd-narrow">
            <span>Clip starts at, s</span>
            <input type="number" min={0} step={0.5} value={offset} onChange={(e) => setOffset(e.target.value)} />
          </label>
        </div>
        {problem && <p className="pl-missing">{problem}</p>}
        {error && (
          <p className="err" role="alert">
            {error}
          </p>
        )}
        <div className="dr-bar">
          <span className="cr-small">Preview changes never render. A new palette does not change MP4 files already made.</span>
          <button type="button" className="btn-primary cr-btn" disabled={!!busy || !!problem} onClick={render}>
            <Clapperboard size={14} /> {busy === 'render' ? 'Rendering… up to 100 s' : 'Create MP4'}
          </button>
        </div>
      </div>

      <figure className="vd-preview" style={{ background: p.bg, color: p.accent }} aria-label="Preview, 9:16">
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
    <section className="cr dr" aria-label="Renders">
      <h2 className="dr-h">Renders</h2>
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
              {/* shortcut: VideoRender has no file URL in the contract yet, so a READY render shows no player; add it with the backend render operation. */}
              {r.status === 'READY' ? (
                <p className="cr-small">Rendered.</p>
              ) : r.status === 'FAILED' ? (
                <p className="err">{r.error || 'Render failed.'}</p>
              ) : (
                <p className="cr-small">Rendering; reload the page later to see the result.</p>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
