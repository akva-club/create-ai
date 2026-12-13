import { useEffect, useState, type ReactNode } from 'react'
import { ArrowRight, ChevronDown, Search, Shuffle, SlidersHorizontal } from 'lucide-react'
import { getApiClient } from '../api/client'
import type { IdeaResearchRun, Project, ResearchData } from '../api/types'
import { STATUS_LABEL, compact, pct, shortDate, shortDateTime } from '../common/format'
import { errorText } from '../api/errors'
import { Badge, Empty, Button, ChoiceChip, ErrorText, Field, Notices, Section, Select, Stats } from '../common/ui'
import { notice } from '../common/notices'

export interface PickedIdea {
  researchRunId: string
  ideaId: string
  title: string
}

type UseIdea = ((idea: PickedIdea) => void) | null

/** Suggest queries from the brief, then let the user start or regroup research explicitly. */
export default function Research({ project, reload, onUse }: { project: Project; reload(): Promise<void>; onUse: UseIdea }): ReactNode {
  const brief = project.brief!
  const [queries, setQueries] = useState<string[]>(['', '', ''])
  const [days, setDays] = useState(7)
  const [runId, setRunId] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  // Query suggestions are read from the API once per brief version; this is not a paid action.
  useEffect(() => {
    let alive = true
    getApiClient().suggestVideoQueries(project.id).then(
      (suggestions) => alive && setQueries((current) => current.some(Boolean) ? current : current.map((_, i) => suggestions[i] ?? '')),
      (e) => alive && setError(errorText(e)),
    )
    return () => void (alive = false)
  }, [project.id, brief.id])

  const filled = queries.map((q) => q.trim()).filter(Boolean)
  const dupes = new Set(filled).size !== filled.length
  const run: IdeaResearchRun | null = project.ideaResearchRuns.find((r) => r.id === runId) ?? project.ideaResearchRuns[0] ?? null

  /** Select the returned research run and reload its saved results. */
  const act = async (key: string, f: () => Promise<IdeaResearchRun>): Promise<void> => {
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
    <Section title="Ideas from TikTok captions" className="cr vd-ideas">
      {brief.actions?.video && <p className="vd-brief">{brief.actions.video}</p>}
      <form className="vd-search"
        onSubmit={(e): void => {
          e.preventDefault()
          if (!filled.length || dupes) return
          void act('run', (): Promise<IdeaResearchRun> => getApiClient().runIdeaResearch(project.id, filled, days))
        }}
      >
        <details open={!run}>
          <summary>
            <SlidersHorizontal size={16} aria-hidden /> Search settings
            <span className="cr-small">{days} days</span>
            <ChevronDown size={16} aria-hidden />
          </summary>
          <div className="vd-form">
            {queries.map((q, i) => (
              <Field key={i} label={`Search term ${i + 1}`}>
                <input value={q} maxLength={180} onChange={(e): void => setQueries(queries.map((x, j) => (j === i ? e.target.value : x)))} placeholder={i ? 'Optional' : 'Add a search term'} />
              </Field>
            ))}
          </div>
          <div className="choice-row" role="group" aria-label="Search period">
            {[7, 30].map((d) => (
              <ChoiceChip key={d} group="days" value={d} selected={days === d} choose={(): void => setDays(d)}>{d} days</ChoiceChip>
            ))}
          </div>
        </details>
        <div className="vd-submit">
          <span className={dupes ? 'pl-missing' : 'cr-small'} aria-live="polite">
            {dupes ? 'Use different search terms.' : filled.length ? `Up to ${filled.length} ${filled.length === 1 ? 'credit' : 'credits'}` : 'Enter a search term.'}
          </span>
          <Button type="submit" variant="primary" icon={<Search size={16} />} busy={busy === 'run' && 'Searching…'} disabled={!!busy || !filled.length || dupes}>
            Find ideas
          </Button>
        </div>
      </form>

      <ErrorText>{error}</ErrorText>

      {run && (
        <Run project={project} run={run} busy={busy} setRunId={setRunId} onUse={onUse} onRegroup={() => act('regroup', () => getApiClient().regroupIdeaResearch(project.id, run.id))} />
      )}
    </Section>
  )
}

/** Select a saved search or regroup its sample without another provider request. */
function Run({ project, run, busy, setRunId, onUse, onRegroup }: { project: Project; run: IdeaResearchRun; busy: string | null; setRunId(id: string): void; onUse: UseIdea; onRegroup(): void }): ReactNode {
  const d = run.data
  const current = run.briefRevisionId === project.brief?.id
  return (
    <>
      <div className="cr-run vd-research-history">
        <Select
          aria-label="Research history"
          value={run.id}
          onChange={setRunId}
          options={project.ideaResearchRuns.map((r) => ({
            value: r.id,
            label: `${shortDateTime(r.createdAt)} · ${r.days} days · ${STATUS_LABEL[r.status] ?? r.status}${r.data?.parentResearchRunId ? ' · regrouped' : ''}`,
          }))}
        />
        {!current && <Badge tone="warn">Older brief</Badge>}
        <Button className="cr-filter" icon={<Shuffle size={14} />} busy={busy === 'regroup' && 'Regrouping…'} disabled={!!busy || !current || !d?.videos.length} onClick={onRegroup} title="Regroups the saved videos; no TikTok request">
          Regroup · 0 API credits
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
function RunWithoutData({ run }: { run: IdeaResearchRun }): ReactNode {
  return run.status === 'RUNNING' ? (
    <Empty title="Research is loading">Results appear here when the run finishes.</Empty>
  ) : (
    <>
      <ErrorText>{run.error || 'Research failed.'}</ErrorText>
      <Empty title="No videos were saved">This run cannot be regrouped. Check the error and run the research again.</Empty>
    </>
  )
}

/** Show complete proposals and keep the sample audit available alongside them. */
function RunData({ run, d, current, onUse }: { run: IdeaResearchRun; d: ResearchData; current: boolean; onUse: UseIdea }): ReactNode {
  return (
    <>
      <details className="vd-sample cr-small">
        <summary>Search details · {d.stats.sampleSize} videos · {d.stats.knownCreatorCount} creators</summary>
        <div className="cr-run">
          <Badge status={run.status} />
          <Badge status={run.generationMode} />
          <span>{run.creditsCharged} {run.creditsCharged === 1 ? 'credit' : 'credits'} used</span>
        </div>
        <p>
          {shortDate(d.windowStart)} – {shortDate(d.windowEnd)} ({d.sourceTimeFilter}) · {d.stats.returnedRecords} returned · {d.stats.duplicateRecords} duplicates ·{' '}
          {d.stats.excludedUnknownDate} without dates · {d.stats.excludedOutsideWindow} outside the window · {d.stats.llmSampleSize} sent to the model · {d.stats.unknownCreatorCount} without an author
          {d.parentResearchRunId && ' · regrouped from saved data'}
        </p>
        <ul className="cr-partial">
          {d.queryResults.map((q) => (
            <li key={q.query}>
              <Badge status={q.status} /> “{q.query}” · {q.returnedCount} videos{q.provenance ? ` · fetched ${shortDateTime(q.provenance.retrievedAt)}` : ''}
            </li>
          ))}
        </ul>
      </details>
      {d.partialErrors.length > 0 && <ul className="cr-partial">
        {d.partialErrors.map((e, i) => (
          <li key={`e${i}`}>
            <Badge tone="warn">{notice(e.code).title}</Badge> {e.query ? `“${e.query}”: ` : ''}
            {e.message}
          </li>
        ))}
      </ul>}

      {d.ideas.length === 0 ? (
        <Empty title="No ideas">The sample had no eligible videos. Try other queries or a 30-day window.</Empty>
      ) : (
        <ul className="cr-grid">
          {d.ideas.map((idea) => (
            <li key={idea.id} className="cr-card">
              <h3><Badge>{idea.id}</Badge> {idea.title}</h3>
              <p className="vd-hook">“{idea.hook}”</p>
              <p>{idea.proposal}</p>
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
              {onUse && (
                <Button variant="primary" className="vd-use" disabled={!current} onClick={(): void => onUse({ researchRunId: run.id, ideaId: idea.id, title: idea.title })}>
                  Use idea <ArrowRight size={15} aria-hidden />
                </Button>
              )}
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
