import { useCallback, useEffect, useRef, useState } from 'react'
import { ExternalLink, RefreshCw, Search, Star } from 'lucide-react'
import { COST, getApiClient } from '../api/client'
import type { AudienceSnapshot, CreatorMatch, Project, ProviderQuota, SearchProgress, SearchRun } from '../api/types'
import { STATUS_LABEL, compact, hue, initials, pct, shortDate } from '../common/format'
import { errorText } from '../api/errors'
import { Badge, Empty, Button, ErrorText, Notices, Stats } from '../common/ui'
import { humanize, notice, type Notice } from '../common/notices'
import Draft from '../outreach/Draft'
import AudienceCountries from './AudienceCountries'
import CreditsBadge from '../integrations/CreditsBadge'
import SearchSteps from './SearchSteps'

const DAY = 86_400_000
const PROGRESS_POLL_MS = 1000
const when = (iso: string) => new Date(iso).toLocaleString('en-GB', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })

interface Props {
  project: Project
  reload(): Promise<void>
}

/** Creator search, cards, audience, shortlist and the invitation draft. Paid actions run only from an explicit button with a price. */
export default function Creators({ project, reload }: Props) {
  const brief = project.brief
  const [query, setQuery] = useState(() => brief?.keywords.slice(0, 3).join(' ') ?? '')
  const [runId, setRunId] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [savedOnly, setSavedOnly] = useState(false)
  const [api] = useState(getApiClient)
  const [quota, setQuota] = useState<ProviderQuota | null>(null)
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

  // Free ledger read; a failure leaves the last known value.
  const loadQuota = useCallback(() => api.providerQuota().then(setQuota, () => undefined), [api])

  useEffect(() => {
    loadQuota()
    api.searchProgress(project.id).then((p) => p && (setProgress(p), setWatching(true)), () => undefined)
  }, [api, project.id, loadQuota])

  // While a search runs, read its counters and the credits once a second, one request pair at a time.
  useEffect(() => {
    if (!searching) {
      setProgress(null)
      return
    }
    let live = true
    let timer = 0
    const tick = async () => {
      const [p] = await Promise.all([api.searchProgress(project.id).catch(() => undefined), loadQuota()])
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
  }, [searching, watching, busy, api, project.id, loadQuota])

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
      await loadQuota()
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
    <div className="cr">
      <section className="cr-search" aria-label="Creator search">
        <p className="muted">
          Searches TikTok creators by your query, then reads their recent videos and scores how well they fit brief v{brief.version}. Nothing runs until you press Find.
        </p>
        <div className="cr-filters" aria-label="Confirmed filters">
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
          <button type="submit" className="btn-primary cr-btn" disabled={!!busy || watching || !query.trim()}>
            <Search size={15} /> {searching ? 'Searching…' : 'Find'}
          </button>
        </form>
        <p className="cr-cost">
          Up to {COST.search} credits per search; fresh cached provider data costs less.
        </p>
        {searching && <SearchSteps query={query} progress={progress} now={now} />}
      </section>

      <ErrorText>{error}</ErrorText>

      {!run ? (
        <Empty title="No searches yet">Adjust the query and press Find.</Empty>
      ) : (
        <>
          <section className="cr-run" aria-label="Search run">
            <label>
              <span className="sr-only">Search history</span>
              <select value={run.id} onChange={(e) => setRunId(e.target.value)}>
                {project.searches.map((s, i) => (
                  <option key={s.id} value={s.id}>
                    {i ? 'Previous version · ' : ''}
                    {when(s.createdAt)} · “{s.query}” · brief v{s.briefVersion} · {STATUS_LABEL[s.status] ?? s.status}
                  </option>
                ))}
              </select>
            </label>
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
            <ul className="cr-grid">
              {matches.map((m) => (
                <CreatorCard
                  key={m.creatorId}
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
      <CreditsBadge quota={quota} live={searching} />
    </div>
  )
}

/** Provider avatar; initials when the URL is missing or no longer loads (TikTok CDN links expire). */
function Avatar({ url, handle, name }: { url: string | null; handle: string; name: string }) {
  const [broken, setBroken] = useState<string | null>(null)
  return (
    <span className="cr-ava" style={{ background: `hsl(${hue(handle)} 45% 32%)` }} aria-hidden>
      {url && url !== broken ? <img src={url} alt="" loading="lazy" referrerPolicy="no-referrer" onError={() => setBroken(url)} /> : initials(name || handle)}
    </span>
  )
}

const COMPLETENESS_LABEL: Record<string, string> = { PARTIAL: 'Partial report', COMPLETE: 'Full report' }

/** Card warnings in plain words; the audience warning is shown in the audience section instead. */
function creatorNotices(m: CreatorMatch): Notice[] {
  return m.warnings.flatMap((code) => {
    if (code === 'AUDIENCE_UNVERIFIED') return []
    if (code !== 'INSUFFICIENT_SAMPLE') return [notice(code)]
    if (!m.videoProvenance) return [notice(code, { title: 'Videos could not be read', detail: 'Views and ER are unknown because the video list was unavailable.' })]
    if (m.videos.length === 0)
      return [notice(code, { title: 'No videos in the last 30 days', detail: 'Views and ER are counted only from videos published in the last 30 days.' })]
    const recent = `${m.videos.length} ${m.videos.length === 1 ? 'video' : 'videos'} from the last 30 days`
    return [notice(code, { title: 'Too few recent videos', detail: `${recent}, ${m.sampleSize} with full stats; ER needs at least 3.` })]
  })
}

interface CardProps {
  m: CreatorMatch
  audience: AudienceSnapshot | null
  saved: boolean
  full: boolean
  busy: string | null
  onToggle(): void
  onRefresh(): void
  onAudience(refresh: boolean): void
}

function CreatorCard({ m, audience, saved, full, busy, onToggle, onRefresh, onAudience }: CardProps) {
  const p = m.profile
  const b = m.scoreBreakdown
  const stale = audience ? Date.now() - Date.parse(audience.provenance.retrievedAt) > DAY : false
  const fit = `Keyword coverage ${pct(b.keywordCoverage)} (${b.matchedKeywords.length ? b.matchedKeywords.join(', ') : 'none matched'} of ${b.keywords.length}); ER component ${b.erComponent.toFixed(2)}. ${b.formula} · ${m.scoreVersion}`
  const sample = m.sampleSize > 0 ? `Videos from the last 30 days: ${shortDate(m.sampleFrom)} – ${shortDate(m.sampleTo)}` : 'No videos with full stats in the last 30 days'
  const updated = [
    `Profile ${when(p.provenance.retrievedAt)}${p.provenance.isCached ? ' (cache)' : ''}`,
    m.videoProvenance ? `videos ${when(m.videoProvenance.retrievedAt)}${m.videoProvenance.isCached ? ' (cache)' : ''}` : 'videos unavailable',
  ].join(' · ')
  return (
    <li className="cr-card" data-inactive={m.inactive || undefined}>
      <header className="cr-head">
        <Avatar url={p.avatarUrl} handle={p.handle} name={p.displayName} />
        <div>
          <a href={p.profileUrl} target="_blank" rel="noreferrer">
            @{p.handle} <ExternalLink size={12} />
          </a>
          <span className="muted cr-name">
            {p.displayName}
            {m.inactive && (
              <span className="cr-inactive" title="No videos in the last 30 days. Inactive creators are listed last.">
                <Badge tone="warn">Inactive</Badge>
              </span>
            )}
          </span>
        </div>
        <button type="button" className="btn-ghost cr-star" aria-pressed={saved} aria-label={saved ? `Remove @${p.handle} from shortlist` : `Add @${p.handle} to shortlist`} disabled={!!busy || (!saved && full)} title={!saved && full ? 'The shortlist holds 3 creators' : undefined} onClick={onToggle}>
          <Star size={16} fill={saved ? 'currentColor' : 'none'} />
        </button>
      </header>
      {p.bio && (
        <p className="cr-bio" title={p.bio}>
          {p.bio}
        </p>
      )}
      <Stats
        items={[
          ['Followers', compact(p.followerCount)],
          ['Views', compact(m.medianViews)],
          ['ER', pct(m.medianEr)],
          ['Videos', <span title={sample}>{m.sampleSize}</span>],
        ]}
      />
      <div className="cr-score" title={fit}>
        <span className="cr-small">Fit</span>
        <div className="cr-bar" role="meter" aria-label="Content fit score out of 100" aria-valuenow={m.contentFitScore} aria-valuemin={0} aria-valuemax={100} aria-description={fit}>
          <i style={{ width: `${Math.min(100, Math.max(0, m.contentFitScore))}%` }} />
        </div>
        <b>{m.contentFitScore.toFixed(0)}</b>
      </div>
      <Notices compact items={creatorNotices(m)} />

      <section className="cr-aud" aria-label={`Audience of @${p.handle}`}>
        <div className="cr-aud-head">
          <b>Audience</b>
          {audience ? (
            <span
              className="muted cr-small"
              title={`${humanize(audience.coverage)} coverage. Measured ${audience.provenance.providerObservedAt ? when(audience.provenance.providerObservedAt) : audience.measurementWindow ?? 'over an unknown period'}; fetched ${when(audience.provenance.retrievedAt)}.`}
            >
              {COMPLETENESS_LABEL[audience.completeness] ?? humanize(audience.completeness)}
            </span>
          ) : (
            <span className="muted cr-small">Not checked</span>
          )}
          {stale && <Badge tone="warn">Older than 24 h</Badge>}
          <Button className="cr-aud-btn" busy={busy === `aud:${m.creatorId}` && 'Checking…'} disabled={!!busy} onClick={() => onAudience(!!audience)}>
            {audience ? 'Refresh' : 'Check'} · {COST.audience} credits
          </Button>
        </div>
        {audience && <AudienceCountries countries={audience.countries} />}
      </section>

      <footer className="cr-foot">
        <span className="muted cr-small" title={updated}>
          Updated {when(m.videoProvenance?.retrievedAt ?? p.provenance.retrievedAt)}
        </span>
        <Button icon={<RefreshCw size={13} />} busy={busy === `metrics:${m.creatorId}` && 'Refreshing…'} disabled={!!busy} onClick={onRefresh}>
          Metrics · {COST.refresh} credits
        </Button>
      </footer>
    </li>
  )
}
