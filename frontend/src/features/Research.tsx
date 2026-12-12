import { useEffect, useState } from 'react'
import { Search, Shuffle } from 'lucide-react'
import { getProjectApi } from '../api/client'
import type { IdeaResearchRun, Project } from '../api/types'
import { compact, pct, shortDate } from '../lib/format'
import { errorText } from '../api/errors'
import { Badge, Empty, MockTag } from '../ui'

export const LANGS = [
  ['uk', 'Ukrainian'],
  ['en', 'English'],
  ['ro', 'Romanian'],
] as const
export const when = (iso: string) => new Date(iso).toLocaleString('en-GB', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })

export interface PickedIdea {
  researchRunId: string
  ideaId: string
  title: string
}

/** Idea research: queries suggested by ideaResearchPlan, an explicit priced run, regroup for 0 API credits, and run history. */
export default function Research({ project, reload, onUse }: { project: Project; reload(): Promise<void>; onUse(idea: PickedIdea): void }) {
  const brief = project.brief!
  const [queries, setQueries] = useState<string[]>(['', '', ''])
  const [days, setDays] = useState(7)
  const [runId, setRunId] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  // Query suggestions load once per brief version; this is not a paid action.
  useEffect(() => {
    let alive = true
    getProjectApi().ideaResearchPlan(project.id, [], 7).then(
      (p) => alive && setQueries([0, 1, 2].map((i) => p.queries[i] ?? '')),
      (e) => alive && setError(errorText(e)),
    )
    return () => void (alive = false)
  }, [project.id, brief.id])

  const filled = queries.map((q) => q.trim()).filter(Boolean)
  const dupes = new Set(filled).size !== filled.length
  const run: IdeaResearchRun | null = project.ideaResearchRuns.find((r) => r.id === runId) ?? project.ideaResearchRuns[0] ?? null

  const act = async (key: string, f: () => Promise<IdeaResearchRun>) => {
    if (busy) return
    setBusy(key)
    setError(null)
    try {
      setRunId((await f()).id)
    } catch (e) {
      setError(errorText(e))
    } finally {
      await reload()
      setBusy(null)
    }
  }

  return (
    <section className="cr" aria-label="Idea research">
      <h2 className="dr-h">Research ideas</h2>
      <p className="muted">
        Reads popular TikTok videos for up to three queries in the chosen window and groups their captions into up to three ideas. It looks at text only, not frames or sound, and one
        snapshot does not prove a trend.
      </p>
      <form
        className="vd-form"
        onSubmit={(e) => {
          e.preventDefault()
          act('run', () => getProjectApi().runIdeaResearch(project.id, filled, days))
        }}
      >
        {queries.map((q, i) => (
          <label key={i} className="vd-field">
            <span>Query {i + 1}</span>
            <input value={q} maxLength={180} onChange={(e) => setQueries(queries.map((x, j) => (j === i ? e.target.value : x)))} placeholder={i ? 'optional' : 'required'} />
          </label>
        ))}
        <fieldset className="vd-seg">
          <legend>Window</legend>
          {[7, 30].map((d) => (
            <label key={d}>
              <input type="radio" name="days" checked={days === d} onChange={() => setDays(d)} /> {d} days
            </label>
          ))}
        </fieldset>
        <div className="dr-bar">
          <span className="cr-small">
            {dupes ? 'Queries must be different.' : `Up to ${filled.length} credits (1 per query); fresh cached pages cost nothing.`}
          </span>
          <button type="submit" className="btn-primary cr-btn" disabled={!!busy || !filled.length || dupes}>
            <Search size={14} /> {busy === 'run' ? 'Researching… up to 90 s' : 'Research'}
          </button>
        </div>
      </form>

      {error && (
        <p className="err" role="alert">
          {error}
        </p>
      )}

      {!run ? (
        <Empty title="No research yet">Check the queries and press Research.</Empty>
      ) : (
        <Run project={project} run={run} busy={busy} setRunId={setRunId} onUse={onUse} onRegroup={() => act('regroup', () => getProjectApi().regroupIdeaResearch(project.id, run.id))} />
      )}
    </section>
  )
}

function Run({ project, run, busy, setRunId, onUse, onRegroup }: { project: Project; run: IdeaResearchRun; busy: string | null; setRunId(id: string): void; onUse(i: PickedIdea): void; onRegroup(): void }) {
  const d = run.data
  const current = run.briefRevisionId === project.brief?.id
  return (
    <>
      <div className="cr-run">
        <label>
          <span className="sr-only">Research history</span>
          <select value={run.id} onChange={(e) => setRunId(e.target.value)}>
            {project.ideaResearchRuns.map((r, i) => (
              <option key={r.id} value={r.id}>
                {i ? 'Previous version · ' : ''}
                {when(r.createdAt)} · {r.days} d · {r.status}
                {r.data.parentResearchRunId ? ' · regrouped' : ''}
              </option>
            ))}
          </select>
        </label>
        <Badge status={run.status} />
        <Badge status={run.generationMode} />
        {getProjectApi().mode === 'mock' && <MockTag />}
        <span className="cr-small">
          {run.creditsCharged} credits
        </span>
        {!current && <Badge tone="warn">Older brief</Badge>}
        <button type="button" className="btn-ghost cr-btn cr-filter" disabled={!!busy || !current || !d.videos.length} onClick={onRegroup} title="Regroups the saved videos; no TikTok request">
          <Shuffle size={14} /> {busy === 'regroup' ? 'Regrouping…' : 'Retry LLM · 0 API credits'}
        </button>
      </div>
      {run.error && <p className="cr-small">{run.error}</p>}
      <p className="cr-small">
        Window {shortDate(d.windowStart)} – {shortDate(d.windowEnd)} ({d.sourceTimeFilter}) · {d.stats.returnedRecords} returned, {d.stats.duplicateRecords} duplicates,{' '}
        {d.stats.excludedUnknownDate} without date, {d.stats.excludedOutsideWindow} outside the window · sample {d.stats.sampleSize} ({d.stats.llmSampleSize} to the model) · authors {d.stats.knownCreatorCount}{' '}
        known, {d.stats.unknownCreatorCount} videos without author
        {d.parentResearchRunId && ' · regrouped from saved data'}
      </p>
      <ul className="cr-partial">
        {d.queryResults.map((q) => (
          <li key={q.query}>
            <Badge status={q.status} /> “{q.query}” · {q.returnedCount} videos{q.provenance ? ` · fetched ${when(q.provenance.retrievedAt)}` : ''}
          </li>
        ))}
        {d.partialErrors.map((e, i) => (
          <li key={`e${i}`}>
            <Badge tone="warn">{e.code}</Badge> {e.query ? `“${e.query}”: ` : ''}
            {e.message}
          </li>
        ))}
      </ul>

      {d.ideas.length === 0 ? (
        <Empty title="No ideas">The sample had no eligible videos. Try other queries or a 30-day window.</Empty>
      ) : (
        <ul className="cr-grid">
          {d.ideas.map((idea) => (
            <li key={idea.id} className="cr-card">
              <p>
                <Badge>{idea.id}</Badge> <b>{idea.title}</b>
              </p>
              <p className="cr-bio">{idea.proposal}</p>
              <p>Hook: “{idea.hook}”</p>
              <dl className="cr-stats">
                <div>
                  <dt>Score</dt>
                  <dd>{idea.score}</dd>
                </div>
                <div>
                  <dt>Videos</dt>
                  <dd>{idea.sampleSize}</dd>
                </div>
                <div>
                  <dt>Authors</dt>
                  <dd>{idea.knownCreatorCount}</dd>
                </div>
                <div>
                  <dt>ER</dt>
                  <dd>{pct(idea.medianEr)}</dd>
                </div>
              </dl>
              {idea.warnings.length > 0 && (
                <p className="cr-warn">
                  {idea.warnings.map((w) => (
                    <Badge key={w} tone="warn">
                      {w}
                    </Badge>
                  ))}
                  <span className="cr-small">ER from {idea.validErSampleSize} videos</span>
                </p>
              )}
              <details className="cr-small">
                <summary>Reference videos ({idea.referenceVideos.length})</summary>
                <ul className="pl-list">
                  {idea.referenceVideos.map((v) => (
                    <li key={v.providerVideoId}>
                      <a href={v.url} target="_blank" rel="noreferrer">
                        {v.evidenceAlias}
                      </a>{' '}
                      {v.caption} · {compact(v.views)} views · {v.ageDays} d old · score {v.researchScore}
                    </li>
                  ))}
                </ul>
                <p className="muted">{d.scoreFormula}</p>
              </details>
              <button type="button" className="btn-primary cr-btn vd-use" disabled={!current} onClick={() => onUse({ researchRunId: run.id, ideaId: idea.id, title: idea.title })}>
                Use idea
              </button>
            </li>
          ))}
        </ul>
      )}
      {d.assumptions.length > 0 && (
        <details className="cr-small">
          <summary>Limits of this sample ({d.assumptions.length})</summary>
          <ul className="pl-list">
            {d.assumptions.map((a) => (
              <li key={a}>{a}</li>
            ))}
          </ul>
        </details>
      )}
    </>
  )
}
