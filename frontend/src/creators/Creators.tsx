import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Star } from 'lucide-react'
import { getApiClient } from '../api/client'
import type { CreatorFiltersInput, Project, SearchProgress, SearchRun } from '../api/types'
import { STATUS_LABEL, shortDateTime } from '../common/format'
import { errorText } from '../api/errors'
import { Badge, Empty, Button, ErrorText, Notices, Select } from '../common/ui'
import { notice } from '../common/notices'
import Draft from '../outreach/Draft'
import CreatorProfile from './CreatorProfile'
import { refreshQuota, useQuotaError } from '../integrations/quota'
import SearchSteps from './SearchSteps'
import SearchControls from './SearchControls'
import { creatorResults } from './results'

const PROGRESS_POLL_MS = 1000

interface Props {
  project: Project
  reload(): Promise<void>
}

/** Creator search, cards, audience, shortlist and the invitation draft. Paid actions run only from an explicit button with a price. */
export default function Creators({ project, reload }: Props): ReactNode {
  const brief = project.brief
  const [query, setQuery] = useState(() => {
    const last = project.searches[0]
    return last?.discovery && last.briefRevisionId === brief?.id ? last.query : ''
  })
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
      try {
        if (key !== 'suggest') {
          await reload()
          await refreshQuota()
        }
      } finally {
        setBusy(null)
      }
    }
  }

  if (!brief) return <Empty title="A brief comes first">Finish the brief to search for creators.</Empty>

  const run: SearchRun | null = project.searches.find((s) => s.id === runId) ?? project.searches[0] ?? null
  const latest = run === project.searches[0]
  const shortlist = project.shortlist.map((x) => x.creatorId)
  const toggle = (id: string) =>
    act(`short:${id}`, () => api.setShortlist(project.id, shortlist.includes(id) ? shortlist.filter((x) => x !== id) : [...shortlist, id]))
  const suggest = () => act('suggest', async () => {
    const topics = await api.suggestCreatorDirections(project.id, query)
    setQuery(topics.join(', '))
  })
  const find = (topics: string, filters: CreatorFiltersInput) =>
    act('search', async () => {
      const r = await api.searchCreators(project.id, topics, filters)
      setSavedOnly(false)
      setRunId(r.id)
    })
  const results = run ? creatorResults(run) : { matches: [], excluded: [] }
  const matches = results.matches.filter(m => !savedOnly || shortlist.includes(m.creatorId))
  const checked = results.matches.length + results.excluded.length

  return (
    <div className="cr cr-discovery">
      <section className="cr-search" aria-label="Creator search">
        {brief.actions?.creators && <p>{brief.actions.creators}</p>}
        <SearchControls query={query} onChange={setQuery} onSuggest={suggest} onSearch={find}
          markets={brief.targetCountries} busy={busy} watching={watching} hasHistory={!!project.searches.length}
          disabled={quotaError?.code === 'PROVIDER_NOT_CONFIGURED'} />
        {quotaError && <Notices items={[quotaError]} />}
        {searching && <SearchSteps query={query} progress={progress} now={now} />}
      </section>

      <ErrorText>{error}</ErrorText>

      {run && (
        <>
          <section className="cr-run" aria-label="Search run">
            {project.searches.length > 1 && <Select
              aria-label="Search history"
              value={run.id}
              onChange={setRunId}
              options={project.searches.map((s, i) => ({
                value: s.id,
                label: `${i ? 'Previous version · ' : ''}${shortDateTime(s.createdAt)} · “${s.query}” · ${STATUS_LABEL[s.status] ?? s.status}`,
              }))}
            />}
            <div className="cr-outcome">
              <strong>{results.matches.length} qualified</strong>
              <span>{checked} checked</span>
              {run.discovery && <>
                <span>{run.discovery.creatorCount} authors</span>
                <span>{run.discovery.videoCount} recent videos</span>
                {run.discovery.skippedCount > 0 && <span>{run.discovery.skippedCount} already checked</span>}
              </>}
              <span>{run.creditsCharged} credits spent</span>
            </div>
            {!latest && <Badge tone="warn">Previous version</Badge>}
            {brief.id !== run.briefRevisionId && <Badge tone="warn">Older brief</Badge>}
            <Button className="cr-filter" icon={<Star size={14} />} aria-pressed={savedOnly} onClick={() => setSavedOnly(!savedOnly)}>
              Shortlist {shortlist.length}/3
            </Button>
          </section>
          {results.excluded.length > 0 && <details className="cr-excluded" key={run.id}>
            <summary>Excluded creators ({results.excluded.length})</summary>
            <ul>{results.excluded.map(({ handle, reasons }) => {
              const item = project.shortlist.find(s => s.handle === handle)
              return <li key={handle}>
                <strong>@{handle}</strong> {reasons.join(' · ')}
                {item && <Button disabled={!!busy} onClick={() => toggle(item.creatorId)}>Remove from shortlist</Button>}
              </li>
            })}</ul>
          </details>}
          {run.status === 'MIXED' && <p className="muted">Some profiles were updated more recently than others.</p>}
          {run.partialErrors.length > 0 && (
            <div aria-label="Partial errors">
              <Notices items={run.partialErrors.map((e, i) => ({ ...notice(e.code, { detail: `${e.handle ? `@${e.handle} · ` : e.query ? `${e.query} · ` : ''}${e.message}` }), code: `${e.code}:${i}` }))} />
            </div>
          )}
          {matches.length === 0 ? (
            <Empty title={savedOnly ? 'Nobody on the shortlist from this run' : run.status === 'FAILED' ? 'Search failed' : 'No qualifying creators'}>
              {savedOnly ? 'Turn the filter off to see all results.' : run.status === 'FAILED' ? 'Check the search error above.' :
                checked ? 'Review the exclusions, try another video topic or adjust the activity and reach filters.' :
                'Try a broader video topic or include previously checked creators.'}
            </Empty>
          ) : (
            <ul className="cr-grid cr-profiles">
              {matches.map((m) => (
                <CreatorProfile
                  key={`${run.id}:${m.creatorId}`}
                  m={m}
                  source={run.references.find(v => v.providerVideoId === m.sourceVideoId)}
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

      {!!shortlist.length && <details className="tool-options"><summary>Invite a creator</summary>
        <Draft project={project} reload={reload} />
      </details>}
    </div>
  )
}
