import { useState } from 'react'
import { Sparkles } from 'lucide-react'
import { getProjectApi } from '../api/client'
import type { CampaignRun, Project, VideoSnapshot } from '../api/types'
import { errorText } from '../api/errors'
import { Badge, Empty, MockTag } from '../ui'

const when = (iso: string) => new Date(iso).toLocaleString('en-GB', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
const weekday = (date: string) => new Date(`${date}T00:00:00Z`).toLocaleDateString('en-GB', { weekday: 'short', day: '2-digit', month: 'short', timeZone: 'UTC' })

/** What generateCampaign still needs: a brief, a search of the current brief version and a shortlisted creator from it. */
function readiness(project: Project) {
  const brief = project.brief
  const search = brief ? (project.searches.find((s) => s.briefRevisionId === brief.id) ?? null) : null
  const crew = search ? project.shortlist.filter((x) => search.matches.some((m) => m.creatorId === x.creatorId)) : []
  const missing = !brief ? 'a finished brief' : !search ? `a creator search for brief v${brief.version}` : !crew.length ? 'a shortlisted creator from the latest search' : null
  return { search, crew, missing }
}

/** Content plan: strategy, 7 days and two scripts. Generation is an explicit action and spends no TikTok credits. */
export default function Plan({ project, reload }: { project: Project; reload(): Promise<void> }) {
  const [runId, setRunId] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const { search, crew, missing } = readiness(project)
  const run = project.campaigns.find((c) => c.id === runId) ?? project.campaigns[0] ?? null

  const generate = async () => {
    if (busy || !search) return
    setBusy(true)
    setError(null)
    try {
      setRunId((await getProjectApi().generateCampaign(project.id, search.id)).id)
    } catch (e) {
      setError(errorText(e))
    } finally {
      await reload()
      setBusy(false)
    }
  }

  return (
    <div className="cr">
      <section className="cr-search" aria-label="Generate the plan">
        <p className="muted">
          Builds a strategy, a 7-day calendar from the brief start date and two short scripts from the latest search and your shortlist. Runs on the local model; it spends no TikTok credits.
        </p>
        {missing ? (
          <p className="pl-missing">Missing: {missing}.</p>
        ) : (
          <p className="cr-small">
            Uses the search “{search!.query}” ({when(search!.createdAt)}) and {crew.map((x) => `@${x.handle}`).join(', ')}.
          </p>
        )}
        <div>
          <button type="button" className="btn-primary cr-btn pl-go" disabled={busy || !!missing} onClick={generate}>
            <Sparkles size={15} /> {busy ? 'Generating… up to a minute' : run ? 'Generate a new version' : 'Generate the plan'}
          </button>
        </div>
      </section>

      {error && (
        <p className="err" role="alert">
          {error}
        </p>
      )}

      {!run ? <Empty title="No plan yet">{missing ? 'Complete the missing step above first.' : 'Press Generate the plan.'}</Empty> : <Campaign project={project} run={run} setRunId={setRunId} />}
    </div>
  )
}

function Campaign({ project, run, setRunId }: { project: Project; run: CampaignRun; setRunId(id: string): void }) {
  const r = run.result
  const latest = run === project.campaigns[0]
  // Evidence links: videos from this project's saved searches.
  const videos = new Map<string, VideoSnapshot>()
  for (const s of project.searches) for (const v of [...s.references, ...s.matches.flatMap((m) => m.videos)]) videos.set(v.providerVideoId, v)
  const handle = (id: string | null) => {
    if (!id) return null
    for (const s of project.searches) {
      const m = s.matches.find((x) => x.creatorId === id)
      if (m) return `@${m.profile.handle}`
    }
    return 'unknown creator'
  }
  const evidence = (ids: string[]) =>
    ids.length > 0 && (
      <p className="cr-small pl-ev">
        Evidence:{' '}
        {ids.map((id, i) => {
          const v = videos.get(id)
          return (
            <span key={id}>
              {i > 0 && ', '}
              {v ? (
                <a href={v.url} target="_blank" rel="noreferrer">
                  video {id.slice(-6)}
                </a>
              ) : (
                `snapshot ${id.slice(-6)}`
              )}
            </span>
          )
        })}
      </p>
    )

  return (
    <>
      <section className="cr-run" aria-label="Plan version">
        <label>
          <span className="sr-only">Plan history</span>
          <select value={run.id} onChange={(e) => setRunId(e.target.value)}>
            {project.campaigns.map((c, i) => (
              <option key={c.id} value={c.id}>
                {i ? 'Previous version · ' : ''}
                {when(c.createdAt)} · {c.status}
              </option>
            ))}
          </select>
        </label>
        <Badge status={run.status} />
        {run.model && <span className="cr-small">{run.model}</span>}
        {getProjectApi().mode === 'mock' && <MockTag />}
        {!latest && <Badge tone="warn">Previous version</Badge>}
        {r && r.briefRevisionId !== project.brief?.id && <Badge tone="warn">Older brief</Badge>}
        {r && latest && project.searches[0] && r.searchRunId !== project.searches[0].id && <Badge tone="warn">Newer search exists</Badge>}
      </section>
      {run.status === 'TEMPLATE_FALLBACK' && <p className="cr-small">Template copy, not model output{run.error ? `: ${run.error}` : '.'}</p>}
      {run.status === 'FAILED' && (
        <p className="err" role="alert">
          {run.error || 'Generation failed.'}
        </p>
      )}

      {r && (
        <>
          <p className="pl-strategy">{r.strategy}</p>

          <section aria-label="7-day calendar">
            <h2 className="dr-h">7 days</h2>
            <ol className="pl-days">
              {r.planItems.map((it) => (
                <li key={it.dayOffset}>
                  <span className="pl-date">
                    Day {it.dayOffset + 1} · {weekday(it.date)}
                  </span>
                  <span>{it.task}</span>
                  <span className="pl-meta">
                    {it.creatorId && <span className="pl-who">{handle(it.creatorId)}</span>}
                    {it.scriptId && <Badge>{it.scriptId}</Badge>}
                  </span>
                </li>
              ))}
            </ol>
          </section>

          <section aria-label="Scripts">
            <h2 className="dr-h">Scripts</h2>
            <ul className="cr-grid">
              {r.videoScripts.map((s) => (
                <li key={s.id} className="cr-card">
                  <p>
                    <Badge>{s.id}</Badge> <b>{s.hook}</b>
                  </p>
                  <ol className="pl-shots">
                    {s.shots.map((shot, i) => (
                      <li key={i}>{shot}</li>
                    ))}
                  </ol>
                  <p className="cr-small">Caption: {s.caption}</p>
                  {evidence(s.evidenceIds)}
                </li>
              ))}
            </ul>
          </section>

          {r.assumptions.length > 0 && (
            <details className="cr-small">
              <summary>Assumptions ({r.assumptions.length})</summary>
              <ul className="pl-list">
                {r.assumptions.map((a) => (
                  <li key={a}>{a}</li>
                ))}
              </ul>
            </details>
          )}
          {r.invitationCreatorId && <p className="cr-small">The invitation for {handle(r.invitationCreatorId)} is in Creators → Invitation draft.</p>}
        </>
      )}
    </>
  )
}
