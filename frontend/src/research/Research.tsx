import { useEffect, useState } from 'react'
import { Search, Shuffle } from 'lucide-react'
import { getApiClient } from '../api/client'
import type { IdeaResearchRun, Project, ResearchData } from '../api/types'
import { STATUS_LABEL, compact, pct, shortDate } from '../common/format'
import { errorText } from '../api/errors'
import { Badge, Empty, Button, ErrorText, Field, Notices, Section, Stats } from '../common/ui'
import { notice } from '../common/notices'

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

/** "Research ideas": queries from ideaResearchPlan (no HTTP), an explicit run with a price, regroup for 0 API credits, run history. */
export default function Research({ project, reload, onUse }: { project: Project; reload(): Promise<void>; onUse(idea: PickedIdea): void }) {
  const brief = project.brief!
  const [queries, setQueries] = useState<string[]>(['', '', ''])
  const [days, setDays] = useState(7)
  const [runId, setRunId] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  // Query suggestions are read from the API once per brief version; this is not a paid action.
  useEffect(() => {
    let alive = true
    getApiClient().ideaResearchPlan(project.id, [], 7).then(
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
    <Section title="Research ideas">
      <p className="muted">
        Reads popular TikTok videos for up to three queries in the chosen window and groups their captions into up to three ideas. It looks at text only, not frames or sound, and one
        snapshot does not prove a trend.
      </p>
      <form
        className="vd-form"
        onSubmit={(e) => {
          e.preventDefault()
          act('run', () => getApiClient().runIdeaResearch(project.id, filled, days))
        }}
      >
        {queries.map((q, i) => (
          <Field key={i} label={`Query ${i + 1}`}>
            <input value={q} maxLength={180} onChange={(e) => setQueries(queries.map((x, j) => (j === i ? e.target.value : x)))} placeholder={i ? 'optional' : 'required'} />
          </Field>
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

      <ErrorText>{error}</ErrorText>

      {!run ? (
        <Empty title="No research yet">Check the queries and press Research.</Empty>
      ) : (
        <Run project={project} run={run} busy={busy} setRunId={setRunId} onUse={onUse} onRegroup={() => act('regroup', () => getApiClient().regroupIdeaResearch(project.id, run.id))} />
      )}
    </Section>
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
                {when(r.createdAt)} · {r.days} d · {STATUS_LABEL[r.status] ?? r.status}
                {r.data?.parentResearchRunId ? ' · regrouped' : ''}
              </option>
            ))}
          </select>
        </label>
        <Badge status={run.status} />
        <Badge status={run.generationMode} />
        <span className="cr-small">
          {run.creditsCharged} credits
        </span>
        {!current && <Badge tone="warn">Older brief</Badge>}
        <Button className="cr-filter" icon={<Shuffle size={14} />} busy={busy === 'regroup' && 'Regrouping…'} disabled={!!busy || !current || !d?.videos.length} onClick={onRegroup} title="Regroups the saved videos; no TikTok request">
          Retry LLM · 0 API credits
        </Button>
      </div>
      {!d ? (
        <RunWithoutData run={run} />
      ) : (
        <>
          {run.error && <p className="cr-small">{run.error}</p>}
          <RunData run={run} d={d} current={current} onUse={onUse} />
        </>
      )}
    </>
  )
}

/** A RUNNING or FAILED run saved no sample: its data is null, so only its status and error are shown. */
function RunWithoutData({ run }: { run: IdeaResearchRun }) {
  return run.status === 'RUNNING' ? (
    <Empty title="Research is loading">Results appear here when the run finishes.</Empty>
  ) : (
    <>
      <ErrorText>{run.error || 'Research failed.'}</ErrorText>
      <Empty title="No videos were saved">This run cannot be regrouped. Check the error and run the research again.</Empty>
    </>
  )
}

function RunData({ run, d, current, onUse }: { run: IdeaResearchRun; d: ResearchData; current: boolean; onUse(i: PickedIdea): void }) {
  return (
    <>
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
            <Badge tone="warn">{notice(e.code).title}</Badge> {e.query ? `“${e.query}”: ` : ''}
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
              <Stats
                items={[
                  ['Score', idea.score],
                  ['Videos', idea.sampleSize],
                  ['Authors', idea.knownCreatorCount],
                  ['ER', pct(idea.medianEr)],
                ]}
              />
              <Notices
                items={idea.warnings.map((code) =>
                  code === 'INSUFFICIENT_SAMPLE'
                    ? notice(code, { title: 'Not enough videos for ER', detail: `${idea.validErSampleSize} ${idea.validErSampleSize === 1 ? 'video has' : 'videos have'} full stats; ER needs at least 3.` })
                    : notice(code),
                )}
              />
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
              <Button variant="primary" className="vd-use" disabled={!current} onClick={() => onUse({ researchRunId: run.id, ideaId: idea.id, title: idea.title })}>
                Use idea
              </Button>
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
