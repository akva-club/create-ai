import { useState, type ReactNode } from 'react'
import { Sparkles } from 'lucide-react'
import { getApiClient } from '../api/client'
import type { CampaignRun, PlanItem, Project } from '../api/types'
import { errorText } from '../api/errors'
import { planSources } from './planning'
import { Badge, Empty, Button, ErrorText, Section, Select, Loading } from '../common/ui'

/** Distinguish saved searches and plan versions by date and local time. */
const when = (iso: string): string => new Date(iso).toLocaleString('en-GB', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
/** Parse a saved date at midnight UTC for consistent calendar labels. */
const utcDate = (date: string): Date => new Date(`${date}T00:00:00Z`)
/** Identify a script within the page without changing board navigation. */
const scriptAnchor = (id: string): string => `plan-script-${id}`

/** Scroll to the selected saved script when it is available on this page. */
function scrollToScript(id: string): void {
  document.getElementById(scriptAnchor(id))?.scrollIntoView({ behavior: 'smooth', block: 'center' })
}

/** Display only persisted plan dates, tasks and recipient assignments. */
function PlanCalendar({ items, handle }: { items: PlanItem[]; handle(id: string): string }): ReactNode {
  const months = [...new Set(items.map((item) => utcDate(item.date).toLocaleDateString('en-GB', {
    month: 'long', year: 'numeric', timeZone: 'UTC',
  })))]
  const today = new Date().toLocaleDateString('en-CA')
  return (
    <div className="pl-cal">
      <p className="pl-cal-month">{months.join(' – ')}</p>
      <ol className="pl-cal-grid" aria-label="Plan calendar">
        {items.map((item) => {
          const date = utcDate(item.date)
          const scriptId = item.scriptId
          const recipient = item.creatorId ? handle(item.creatorId) : null
          return (
            <li key={item.dayOffset} className={`pl-cal-cell${item.date === today ? ' is-today' : ''}`}>
              <div className="pl-cal-head">
                <span className="pl-cal-wd">{date.toLocaleDateString('en-GB', { weekday: 'short', timeZone: 'UTC' })}</span>
                <span className="pl-date">Day {item.dayOffset + 1}</span>
              </div>
              <div className="pl-cal-head">
                <time className="pl-cal-num" dateTime={item.date}>{date.getUTCDate()}</time>
                {scriptId && (
                  <button type="button" className="pl-script-link" aria-label={`Go to script ${scriptId}`} onClick={() => scrollToScript(scriptId)}>
                    <Badge>{scriptId}</Badge>
                  </button>
                )}
              </div>
              <p className="pl-cal-task">{item.task}</p>
              {recipient && <span className="pl-who" title={recipient}>{recipient}</span>}
            </li>
          )
        })}
      </ol>
    </div>
  )
}

/** Content plan: strategy, 7 days, two scripts. Generation is an explicit action, without TikTok credits. */
export default function Plan({ project, reload }: { project: Project; reload(): Promise<void> }): ReactNode {
  const [runId, setRunId] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [searchId, setSearchId] = useState<string | null>(null)
  const sources = planSources(project)
  const selected = sources.find(({ search }) => search.id === searchId)
  const missing = !project.brief ? 'A saved brief is required.'
    : searchId && !selected ? 'The selected evidence is unavailable for this brief. Choose another source.' : null
  const run = project.campaigns.find((c) => c.id === runId) ?? project.campaigns[0] ?? null

  /** Request a new version with exactly the selected source and refresh the run history. */
  const generate = async (): Promise<void> => {
    if (busy || missing) return
    setBusy(true)
    setError(null)
    try {
      setRunId((await getApiClient().generateCampaign(project.id, searchId)).id)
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
        {project.brief?.actions?.plan && <Section title="Proposed sequence"><p>{project.brief.actions.plan}</p></Section>}
        <p className="muted">
          Build a seven-day posting calendar and two scripts from the release brief.
        </p>
        {(sources.length > 0 || searchId) && (
          <Select aria-label="Planning context" value={searchId ?? ''} disabled={busy}
            placeholder="Unavailable search" onChange={(value): void => setSearchId(value || null)}
            options={[
              { value: '', label: 'Release brief' },
              ...sources.map(({ search }) => ({ value: search.id, label: `Brief and search “${search.query}” · ${when(search.createdAt)}` })),
            ]} />
        )}
        {missing ? <p className="pl-missing" role="alert">{missing}</p> : selected ? (
          <p className="cr-small">
            {selected.search.references.length === 1 ? 'One saved reference.' : `${selected.search.references.length} saved references.`}{' '}
            {selected.recipients.length ? `Assign posts to ${selected.recipients.map((item) => `@${item.handle}`).join(', ')}.` : 'Creator assignments remain open.'}
          </p>
        ) : <p className="cr-small">Uses brief v{project.brief?.version}. No creator search or shortlist is required.</p>}
        <div>
          <Button variant="primary" className="pl-go" icon={<Sparkles size={15} />} busy={busy && 'Generating the plan…'} disabled={!!missing} onClick={generate}>
            {run ? 'Generate a new version' : 'Generate the plan'}
          </Button>
        </div>
      </section>

      <ErrorText>{error}</ErrorText>

      {!run ? <Empty title="No plan yet">{!missing && 'Press Generate the plan.'}</Empty> : <Campaign project={project} run={run} setRunId={setRunId} />}
    </div>
  )
}

/** Render a saved version with citations restricted to that version's selected search. */
function Campaign({ project, run, setRunId }: { project: Project; run: CampaignRun; setRunId(id: string): void }): ReactNode {
  const r = run.result
  const latest = run === project.campaigns[0]
  const source = project.searches.find((search) => search.id === r?.searchRunId)
  const videos = source ? [...source.references, ...source.matches.flatMap((match) => match.videos)] : []
  /** Resolve the recipient within the search used by this version. */
  const handle = (id: string): string => {
    const match = source?.matches.find((item) => item.creatorId === id)
    return match ? `@${match.profile.handle}` : 'unknown creator'
  }
  /** A snapshot can cover several videos. Team playbooks have no external video. */
  const evidence = (ids: string[]): ReactNode =>
    ids.length > 0 && (
      <p className="cr-small pl-ev">
        Evidence:{' '}
        {ids.map((id, i) => {
          const cited = videos.filter((video) => video.provenance?.snapshotId === id)
          return (
            <span key={id}>
              {i > 0 && ', '}
              {id.startsWith('PB-') ? `playbook ${id.slice(3)}` : `snapshot ${id.slice(-6)}`}
              {cited.map((video) => (
                <a key={video.providerVideoId} href={video.url} target="_blank" rel="noreferrer"> · video {video.providerVideoId.slice(-6)}</a>
              ))}
            </span>
          )
        })}
      </p>
    )

  return (
    <>
      <section className="cr-run" aria-label="Plan version">
        <Select aria-label="Plan history" value={run.id} onChange={setRunId}
          options={project.campaigns.map((campaign, index) => ({
            value: campaign.id,
            label: `${index ? 'Previous version · ' : ''}${when(campaign.createdAt)} · ${campaign.status === 'RUNNING' ? 'Loading' : campaign.status}`,
          }))} />
        {run.status === 'RUNNING' ? <Loading label="Generating the plan" lines={1} /> : <Badge status={run.status} />}
        {run.model && <span className="cr-small">{run.model}</span>}
        {!latest && <Badge tone="warn">Previous version</Badge>}
        {r && r.briefRevisionId !== project.brief?.id && <Badge tone="warn">Older brief</Badge>}
      </section>
      {run.status === 'FAILED' && <ErrorText>{run.error || 'Generation failed.'}</ErrorText>}

      {r && (
        <>
          <p className="cr-small">{source ? `Context includes the search “${source.query}” from ${when(source.createdAt)}.` : r.searchRunId ? 'The saved search is unavailable.' : 'Context uses the release brief. Creator assignments are open.'}</p>
          <section className="pl-ai" aria-label="Strategy">
            <p className="pl-ai-head">
              <Sparkles size={14} aria-hidden /> Strategy <span className="pl-ai-src">AI-generated</span>
            </p>
            <p className="pl-strategy">{r.strategy}</p>
          </section>

          <Section title="7 days" className="">
            <PlanCalendar items={r.planItems} handle={handle} />
          </Section>

          <Section title="Scripts" className="">
            <ul className="cr-grid">
              {r.videoScripts.map((s) => (
                <li key={s.id} id={scriptAnchor(s.id)} className="cr-card pl-script">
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
          </Section>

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
