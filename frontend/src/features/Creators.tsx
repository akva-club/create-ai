import { useState } from 'react'
import { ExternalLink, RefreshCw, Search, Star } from 'lucide-react'
import { COST, getProjectApi } from '../api/client'
import type { AudienceSnapshot, CreatorMatch, Project, SearchRun } from '../api/types'
import { compact, hue, initials, pct, shortDate } from '../lib/format'
import { errorText } from '../api/errors'
import { Badge, Empty, MockTag } from '../ui'
import Draft from './Draft'

const DAY = 86_400_000
const when = (iso: string) => new Date(iso).toLocaleString('en-GB', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })

interface Props {
  project: Project
  reload(): Promise<void>
}

/** Creator search, cards, audience, shortlist and the invitation draft. Paid actions run only from a button that shows the price. */
export default function Creators({ project, reload }: Props) {
  const brief = project.brief
  const [query, setQuery] = useState(() => brief?.keywords.slice(0, 3).join(' ') ?? '')
  const [runId, setRunId] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [savedOnly, setSavedOnly] = useState(false)
  const [api] = useState(getProjectApi)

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
          <button type="submit" className="btn-primary cr-btn" disabled={!!busy || !query.trim()}>
            <Search size={15} /> {busy === 'search' ? 'Searching…' : 'Find'}
          </button>
        </form>
        <p className="cr-cost">
          Up to {COST.search} credits per search; fresh cached provider data costs less.
        </p>
      </section>

      {error && (
        <p className="err" role="alert">
          {error}
        </p>
      )}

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
                    {when(s.createdAt)} · “{s.query}” · brief v{s.briefVersion} · {s.status}
                  </option>
                ))}
              </select>
            </label>
            <Badge status={run.status} />
            {api.mode === 'mock' && <MockTag />}
            <span className="muted">
              {run.creditsCharged} credits · {run.matches.length} creators
            </span>
            {!latest && <Badge tone="warn">Previous version</Badge>}
            {brief.id !== run.briefRevisionId && <Badge tone="warn">Older brief</Badge>}
            <button type="button" className="btn-ghost cr-btn cr-filter" aria-pressed={savedOnly} onClick={() => setSavedOnly(!savedOnly)}>
              <Star size={14} /> Shortlist {shortlist.length}/3
            </button>
          </section>
          {run.status === 'MIXED' && <p className="muted">Mixed run: refreshed creators have newer snapshots than the rest; check each card’s timestamps.</p>}
          {run.partialErrors.length > 0 && (
            <ul className="cr-partial" aria-label="Partial errors">
              {run.partialErrors.map((e, i) => (
                <li key={i}>
                  <Badge tone="warn">{e.code}</Badge> {e.handle ? `@${e.handle}: ` : ''}
                  {e.message}
                </li>
              ))}
            </ul>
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
    </div>
  )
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
  return (
    <li className="cr-card">
      <header className="cr-head">
        <span className="cr-ava" style={{ background: `hsl(${hue(p.handle)} 45% 32%)` }} aria-hidden>
          {initials(p.displayName || p.handle)}
        </span>
        <div>
          <a href={p.profileUrl} target="_blank" rel="noreferrer">
            @{p.handle} <ExternalLink size={12} />
          </a>
          <span className="muted">{p.displayName}</span>
        </div>
        <button type="button" className="btn-ghost cr-star" aria-pressed={saved} aria-label={saved ? `Remove @${p.handle} from shortlist` : `Add @${p.handle} to shortlist`} disabled={!!busy || (!saved && full)} title={!saved && full ? 'The shortlist holds 3 creators' : undefined} onClick={onToggle}>
          <Star size={16} fill={saved ? 'currentColor' : 'none'} />
        </button>
      </header>
      {p.bio && <p className="cr-bio">{p.bio}</p>}
      <dl className="cr-stats">
        <div>
          <dt>Followers</dt>
          <dd>{compact(p.followerCount)}</dd>
        </div>
        <div>
          <dt>Median views</dt>
          <dd>{compact(m.medianViews)}</dd>
        </div>
        <div>
          <dt>ER</dt>
          <dd>{pct(m.medianEr)}</dd>
        </div>
        <div>
          <dt>Sample</dt>
          <dd>
            {m.sampleSize} {m.sampleSize === 1 ? 'video' : 'videos'}
          </dd>
        </div>
      </dl>
      {m.sampleSize > 0 && (
        <p className="muted cr-small">
          Videos {shortDate(m.sampleFrom)} – {shortDate(m.sampleTo)}
        </p>
      )}
      <div className="cr-score">
        <div className="cr-bar" role="meter" aria-label="Content fit score" aria-valuenow={m.contentFitScore} aria-valuemin={0} aria-valuemax={1}>
          <i style={{ width: `${Math.round(m.contentFitScore * 100)}%` }} />
        </div>
        <b>{m.contentFitScore.toFixed(2)}</b>
      </div>
      <details className="cr-small">
        <summary>Score breakdown</summary>
        <p>
          Keyword coverage {pct(b.keywordCoverage)} ({b.matchedKeywords.length ? b.matchedKeywords.join(', ') : 'none matched'} of {b.keywords.length}); ER component {b.erComponent.toFixed(2)}.
        </p>
        <p className="muted">
          {b.formula} · {m.scoreVersion}
        </p>
      </details>
      {m.warnings.length > 0 && (
        <p className="cr-warn">
          {m.warnings.map((w) => (
            <Badge key={w} tone="warn">
              {w}
            </Badge>
          ))}
        </p>
      )}

      <section className="cr-aud" aria-label={`Audience of @${p.handle}`}>
        <p>
          <b>Audience</b> {audience ? <Badge tone="info">{audience.verification}</Badge> : <Badge>{m.audienceVerification}</Badge>}
          {stale && <Badge tone="warn">Older than 24 h</Badge>}
        </p>
        {audience ? (
          <>
            <ul className="cr-countries">
              {audience.countries.map((c) => (
                <li key={c.countryCode}>
                  {c.countryCode} {pct(c.share)}
                </li>
              ))}
            </ul>
            <p className="muted cr-small">
              {audience.completeness === 'PARTIAL' ? 'Incomplete report' : audience.completeness}, coverage {audience.coverage.toLowerCase()}. Measured:{' '}
              {audience.provenance.providerObservedAt ? when(audience.provenance.providerObservedAt) : audience.measurementWindow ?? 'unknown'}; fetched {when(audience.provenance.retrievedAt)}.
            </p>
          </>
        ) : (
          <p className="muted cr-small">Not checked. Content fit says nothing about where the audience lives.</p>
        )}
        <button type="button" className="btn-ghost cr-btn" disabled={!!busy} onClick={() => onAudience(!!audience)}>
          {busy === `aud:${m.creatorId}` ? 'Checking…' : audience ? `Refresh audience · ${COST.audience} credits` : `Check audience · ${COST.audience} credits`}
        </button>
      </section>

      <footer className="cr-foot">
        <span className="muted cr-small">
          Profile {when(p.provenance.retrievedAt)}
          {p.provenance.isCached ? ' (cache)' : ''}
          {m.videoProvenance ? ` · videos ${when(m.videoProvenance.retrievedAt)}${m.videoProvenance.isCached ? ' (cache)' : ''}` : ' · videos unavailable'}
        </span>
        <button type="button" className="btn-ghost cr-btn" disabled={!!busy} onClick={onRefresh}>
          <RefreshCw size={13} /> {busy === `metrics:${m.creatorId}` ? 'Refreshing…' : `Metrics · ${COST.refresh} credits`}
        </button>
      </footer>
    </li>
  )
}
