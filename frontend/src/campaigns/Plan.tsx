import { useState } from 'react'
import { Sparkles } from 'lucide-react'
import { getApiClient } from '../api/client'
import type { CampaignRun, Project, VideoSnapshot } from '../api/types'
import { errorText } from '../api/errors'
import { Badge, Empty, Button, ErrorText, Field, Section } from '../common/ui'

const when = (iso: string) => new Date(iso).toLocaleString('en-GB', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })

type CalendarDay = { date: string; task: string; handle: string; scriptId: string | null }

// shortcut: fixed mock days for the calendar layout, replace with r.planItems once the design is settled.
const MOCK_PLAN_DAYS: CalendarDay[] = [
  { date: '2026-12-12', task: 'Agree on rights, the track excerpt, and the campaign objective.', handle: '@tungnguyen.com02', scriptId: null },
  { date: '2026-12-13', task: 'Review the shortlist, saved audience evidence, and confirmed rates.', handle: '@tungnguyen.com02', scriptId: null },
  { date: '2026-12-14', task: 'Edit the invitation and agree on collaboration outside the application.', handle: '@tungnguyen.com02', scriptId: null },
  { date: '2026-12-15', task: 'Prepare and discuss the first script.', handle: '@tungnguyen.com02', scriptId: 'S1' },
  { date: '2026-12-16', task: 'Prepare a second creative direction.', handle: '@tungnguyen.com02', scriptId: 'S2' },
  { date: '2026-12-17', task: 'Agree on copy, collaboration disclosure, and publication timing.', handle: '@tungnguyen.com02', scriptId: null },
  { date: '2026-12-18', task: 'Record observations and formulate the next hypothesis.', handle: '@tungnguyen.com02', scriptId: null },
]

const utcDate = (date: string) => new Date(`${date}T00:00:00Z`)
const isoDate = (d: Date) => d.toISOString().slice(0, 10)
const monthTitle = (d: Date) => d.toLocaleDateString('en-GB', { month: 'long', year: 'numeric', timeZone: 'UTC' })
const DAY_MS = 86_400_000
const weekdayName = (d: Date) => d.toLocaleDateString('en-GB', { weekday: 'short', timeZone: 'UTC' })

/** DOM id of a script card; the app routes by URL hash, so badges scroll with JS instead of #anchors. */
const scriptAnchor = (id: string) => `plan-script-${id}`

/** Scrolls the script card with this id into view; does nothing when the script is not rendered. */
function scrollToScript(id: string): void {
  document.getElementById(scriptAnchor(id))?.scrollIntoView({ behavior: 'smooth', block: 'center' })
}

const MIN_PLAN_DAYS = 7
const MAX_PLAN_DAYS = 365

/** Day count typed by the person, clamped to MIN_PLAN_DAYS..MAX_PLAN_DAYS; anything unparsable counts as the minimum. */
const planDayCount = (text: string) => Math.min(MAX_PLAN_DAYS, Math.max(MIN_PLAN_DAYS, Number.parseInt(text, 10) || MIN_PLAN_DAYS))

/** Calendar of the plan that starts on the first post day: `days` consecutive cells, plan days carry their task, creator and script. */
function PlanCalendar({ items, days }: { items: CalendarDay[]; days: number }) {
  if (!items.length) return null
  const today = isoDate(new Date())
  const start = utcDate(items[0].date).getTime()
  const dates = Array.from({ length: days }, (_, i) => isoDate(new Date(start + i * DAY_MS)))
  const byDate = new Map(items.map((it) => [it.date, it]))
  const months = [...new Set(dates.map((date) => monthTitle(utcDate(date))))]
  return (
    <div className="pl-cal">
      <p className="pl-cal-month">{months.join(' – ')}</p>
      <ol className="pl-cal-grid" aria-label="Plan calendar">
        {dates.map((date, i) => {
          const d = utcDate(date)
          const it = byDate.get(date)
          return (
            <li key={date} className={`pl-cal-cell${it ? '' : ' is-free'}${date === today ? ' is-today' : ''}`}>
              <div className="pl-cal-head">
                <span className="pl-cal-wd">{weekdayName(d)}</span>
                <span className="pl-date">Day {i + 1}</span>
              </div>
              <div className="pl-cal-head">
                <span className="pl-cal-num">{d.getUTCDate()}</span>
                {it?.scriptId && (
                  <button type="button" className="pl-script-link" aria-label={`Go to script ${it.scriptId}`} onClick={() => scrollToScript(it.scriptId!)}>
                    <Badge>{it.scriptId}</Badge>
                  </button>
                )}
              </div>
              {it ? (
                <>
                  <p className="pl-cal-task">{it.task}</p>
                  <span className="pl-who" title={it.handle}>
                    {it.handle}
                  </span>
                </>
              ) : (
                <p className="pl-cal-task muted">No post planned.</p>
              )}
            </li>
          )
        })}
      </ol>
    </div>
  )
}

/** What generateCampaign is missing: a brief, a search for the current brief version, and at least one creator from it in the shortlist. */
function readiness(project: Project) {
  const brief = project.brief
  const search = brief ? (project.searches.find((s) => s.briefRevisionId === brief.id) ?? null) : null
  const crew = search ? project.shortlist.filter((x) => search.matches.some((m) => m.creatorId === x.creatorId)) : []
  const missing = !brief ? 'a finished brief' : !search ? `a creator search for brief v${brief.version}` : !crew.length ? 'a shortlisted creator from the latest search' : null
  return { search, crew, missing }
}

/** Content plan: strategy, a calendar of a chosen number of days, two scripts. Generation is an explicit action, without TikTok credits. */
export default function Plan({ project, reload }: { project: Project; reload(): Promise<void> }) {
  const [runId, setRunId] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [daysText, setDaysText] = useState(String(MIN_PLAN_DAYS))
  const days = planDayCount(daysText)
  // shortcut: the calendar length is kept in page state, the API does not take or return it yet.
  const [planDays, setPlanDays] = useState(MIN_PLAN_DAYS)
  const { search, crew, missing } = readiness(project)
  const run = project.campaigns.find((c) => c.id === runId) ?? project.campaigns[0] ?? null

  const generate = async () => {
    if (busy || !search) return
    setBusy(true)
    setError(null)
    try {
      setRunId((await getApiClient().generateCampaign(project.id, search.id)).id)
      setPlanDays(days)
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
          Builds a strategy, a calendar of the chosen length from the brief start date and two short scripts from the latest search and your shortlist. Runs on the local model; it spends no TikTok credits.
        </p>
        {missing ? (
          <p className="pl-missing">Missing: {missing}.</p>
        ) : (
          <p className="cr-small">
            Uses the search “{search!.query}” ({when(search!.createdAt)}) and {crew.map((x) => `@${x.handle}`).join(', ')}.
          </p>
        )}
        <Field label="Plan length, days" narrow>
          <input type="number" min={MIN_PLAN_DAYS} max={MAX_PLAN_DAYS} value={daysText} onChange={(e) => setDaysText(e.target.value)} onBlur={() => setDaysText(String(days))} />
        </Field>
        <div>
          <Button variant="primary" className="pl-go" icon={<Sparkles size={15} />} busy={busy && 'Generating… up to a minute'} disabled={!!missing} onClick={generate}>
            {run ? 'Generate a new version' : 'Generate the plan'}
          </Button>
        </div>
      </section>

      <ErrorText>{error}</ErrorText>

      {!run ? <Empty title="No plan yet">{missing ? 'Complete the missing step above first.' : 'Press Generate the plan.'}</Empty> : <Campaign project={project} run={run} days={planDays} />}
    </div>
  )
}

function Campaign({ project, run, days }: { project: Project; run: CampaignRun; days: number }) {
  const r = run.result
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
      {run.status === 'TEMPLATE_FALLBACK' && <p className="cr-small">Template copy, not model output{run.error ? `: ${run.error}` : '.'}</p>}
      {run.status === 'FAILED' && <ErrorText>{run.error || 'Generation failed.'}</ErrorText>}

      {r && (
        <>
          <section className="pl-ai" aria-label="Strategy">
            <p className="pl-ai-head">
              <Sparkles size={14} aria-hidden /> Strategy <span className="pl-ai-src">AI-generated</span>
            </p>
            <p className="pl-strategy">{r.strategy}</p>
          </section>

          <Section title={`${days} days`} className="">
            <PlanCalendar items={MOCK_PLAN_DAYS} days={days} />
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
