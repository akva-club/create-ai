import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Search, Star } from 'lucide-react'
import { COST, getApiClient } from '../api/client'
import type { Project, SearchProgress, SearchRun } from '../api/types'
import { STATUS_LABEL, shortDateTime } from '../common/format'
import { errorText } from '../api/errors'
import { Badge, Empty, Button, ErrorText, Notices, Select } from '../common/ui'
import { notice } from '../common/notices'
import Draft from '../outreach/Draft'
import CreatorProfile from './CreatorProfile'
import { refreshQuota, useQuotaError } from '../integrations/quota'
import SearchSteps from './SearchSteps'

const PROGRESS_POLL_MS = 1000

interface Props {
  project: Project
  reload(): Promise<void>
}

/** Creator search, cards, audience, shortlist and the invitation draft. Paid actions run only from an explicit button with a price. */
export default function Creators({ project, reload }: Props): ReactNode {
  const brief = project.brief
  const [query, setQuery] = useState(() => brief?.keywords.slice(0, 3).join(' ') ?? '')
  const [runId, setRunId] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [savedOnly, setSavedOnly] = useState(false)
  const [api] = useState(getApiClient)
  const quotaError = useQuotaError()
  const [progress, setProgress] = useState<SearchProgress | null>(null)
  // A search started elsewhere (another tab, or before a page reload) is followed until it ends.
  const [watching, setWatching] = useState(false)
  const [now, setNow] = useState(Date.now)
  const searching = busy === 'search' || watching
  // The latest reload without restarting the poll whenever the parent re-renders.
  const reloadRef = useRef(reload)
  useEffect(() => {
    reloadRef.current = reload
  }, [reload])

  useEffect(() => {
    refreshQuota()
    api.searchProgress(project.id).then((p) => p && (setProgress(p), setWatching(true)), () => undefined)
  }, [api, project.id])

  // While a search runs, read its counters and the credits once a second, one request pair at a time.
  useEffect(() => {
    if (!searching) {
      setProgress(null)
      return
    }
    let live = true
    let timer = 0
    const tick = async () => {
      const [p] = await Promise.all([api.searchProgress(project.id).catch(() => undefined), refreshQuota()])
      if (!live) return
      setNow(Date.now())
      if (p !== undefined) setProgress(p)
      if (p === null && watching && busy !== 'search') {
        setWatching(false)
        await reloadRef.current()
        return
      }
      timer = window.setTimeout(tick, PROGRESS_POLL_MS)
    }
    tick()
    return () => {
      live = false
      window.clearTimeout(timer)
    }
  }, [searching, watching, busy, api, project.id])

  // One action at a time (double-click guard); after any outcome reload the project, with no automatic retry.
  const act = async (key: string, f: () => Promise<unknown>) => {
    if (busy) return
    setBusy(key)
    setError(null)
    try {
      await f()
    } catch (e) {
      setError(errorText(e))
    } finally {
      await reload()
      await refreshQuota()
      setBusy(null)
    }
  }

  if (!brief) return <Empty title="A brief comes first">Finish the brief to search for creators.</Empty>

  const run: SearchRun | null = project.searches.find((s) => s.id === runId) ?? project.searches[0] ?? null
  const latest = run === project.searches[0]
  const shortlist = project.shortlist.map((x) => x.creatorId)
  const toggle = (id: string) =>
    act(`short:${id}`, () => api.setShortlist(project.id, shortlist.includes(id) ? shortlist.filter((x) => x !== id) : [...shortlist, id]))
  const find = () =>
    act('search', async () => {
      const r = await api.searchCreators(project.id, query)
      setRunId(r.id)
    })
  const matches = run ? run.matches.filter((m) => !savedOnly || shortlist.includes(m.creatorId)) : []

  return (
    <div className="cr cr-discovery">
      <section className="cr-search" aria-label="Creator search">
        {brief.actions?.creators && <p>{brief.actions.creators}</p>}
        <p className="muted">
          Find TikTok creators and rank their recent videos against brief v{brief.version} using keyword coverage and engagement. Search starts when you press Find.
        </p>
        <div className="cr-filters" aria-label="Brief filters">
          <span>Genre: {brief.genre}</span>
          <span>Languages: {brief.languages.join(', ')}</span>
          <span>Countries: {brief.targetCountries.join(', ')}</span>
          {brief.targetRegion && <span>Region: {brief.targetRegion}</span>}
        </div>
        <form
          className="cr-query"
          onSubmit={(e) => {
            e.preventDefault()
            find()
          }}
        >
          <label className="sr-only" htmlFor="cr-q">
            Search query
          </label>
          <input id="cr-q" value={query} maxLength={200} onChange={(e) => setQuery(e.target.value)} placeholder="e.g. ukrainian indie singer" />
          <button type="submit" className="btn-primary cr-btn" disabled={!!busy || watching || !query.trim() || quotaError?.code === 'PROVIDER_NOT_CONFIGURED'}>
            <Search size={15} /> {searching ? 'Searching…' : 'Find'}
          </button>
        </form>
        {quotaError && <Notices items={[quotaError]} />}
        <p className="cr-cost">
          Up to {COST.search} credits per search; fresh cached provider data costs less.
        </p>
        {searching && <SearchSteps query={query} progress={progress} now={now} />}
      </section>

      <ErrorText>{error}</ErrorText>

      {!run ? (
        <Empty title="No searches yet">{!quotaError && 'Adjust the query and press Find.'}</Empty>
      ) : (
        <>
          <section className="cr-run" aria-label="Search run">
            <Select
              aria-label="Search history"
              value={run.id}
              onChange={setRunId}
              options={project.searches.map((s, i) => ({
                value: s.id,
                label: `${i ? 'Previous version · ' : ''}${shortDateTime(s.createdAt)} · “${s.query}” · brief v${s.briefVersion} · ${STATUS_LABEL[s.status] ?? s.status}`,
              }))}
            />
            <Badge status={run.status} />
            <span className="muted">
              {run.creditsCharged} credits · {run.matches.length} creators
            </span>
            {!latest && <Badge tone="warn">Previous version</Badge>}
            {brief.id !== run.briefRevisionId && <Badge tone="warn">Older brief</Badge>}
            <Button className="cr-filter" icon={<Star size={14} />} aria-pressed={savedOnly} onClick={() => setSavedOnly(!savedOnly)}>
              Shortlist {shortlist.length}/3
            </Button>
          </section>
          {run.status === 'MIXED' && <p className="muted">Mixed run: refreshed creators have newer snapshots than the rest; check each card’s timestamps.</p>}
          {run.partialErrors.length > 0 && (
            <div aria-label="Partial errors">
              <Notices items={run.partialErrors.map((e, i) => ({ ...notice(e.code, { detail: `${e.handle ? `@${e.handle}: ` : ''}${e.message}` }), code: `${e.code}:${i}` }))} />
            </div>
          )}
          {matches.length === 0 ? (
            <Empty title={savedOnly ? 'Nobody on the shortlist from this run' : 'No creators found'}>{savedOnly ? 'Turn the filter off to see all results.' : 'Try another query.'}</Empty>
          ) : (
            <ul className="cr-grid cr-profiles">
              {matches.map((m) => (
                <CreatorProfile
                  key={`${run.id}:${m.creatorId}`}
                  m={m}
                  audience={project.audiences.find((a) => a.creatorId === m.creatorId) ?? null}
                  saved={shortlist.includes(m.creatorId)}
                  full={shortlist.length >= 3}
                  busy={busy}
                  onToggle={() => toggle(m.creatorId)}
                  onRefresh={() => act(`metrics:${m.creatorId}`, async () => setRunId((await api.refreshCreatorMetrics(project.id, run.id, m.creatorId)).id))}
                  onAudience={(refresh) => act(`aud:${m.creatorId}`, () => api.verifyAudience(project.id, m.creatorId, refresh))}
                />
              ))}
            </ul>
          )}
        </>
      )}

      <Draft project={project} reload={reload} />
    </div>
  )
}
