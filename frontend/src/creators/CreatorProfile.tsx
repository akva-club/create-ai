import { useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { ArrowUpRight, BadgeCheck, Check, ChevronDown, ChevronUp, Forward, Grid3X3, Heart, Play, RefreshCw, Star, Users } from 'lucide-react'
import { COST } from '../integrations/costs'
import type { AudienceSnapshot, CreatorMatch, CreatorSnapshot, VideoSnapshot } from '../api/types'
import { compact, hue, initials, pct, shortDate, shortDateTime } from '../common/format'
import { Badge, Button, Notices, Stats } from '../common/ui'
import { humanize, notice, type Notice } from '../common/notices'
import AudienceCountries from './AudienceCountries'
import tiktok from './tiktok.svg'

const DAY = 86_400_000
const COLUMNS = 3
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
    return [notice(code, { title: 'Too few recent videos', detail: `${recent}, ${m.sampleSize} with full stats. ER needs at least 3.` })]
  })
}

interface CardProps {
  m: CreatorMatch
  source?: VideoSnapshot
  audience: AudienceSnapshot | null
  saved: boolean
  full: boolean
  busy: string | null
  onToggle(): void
  onRefresh(): void
  onAudience(refresh: boolean): void
}

/** Keep the saved text available when a signed image URL has expired. */
function ProfileImage({ url, children }: { url: string | null; children: ReactNode }): ReactNode {
  const [failed, setFailed] = useState<string | null>(null)
  if (!url || url === failed) return children
  return <img src={url} alt="" loading="lazy" decoding="async" referrerPolicy="no-referrer" onError={() => setFailed(url)} />
}

/** Copy the public profile link without sharing any campaign information. */
function ProfileLink({ profile }: { profile: CreatorSnapshot }): ReactNode {
  const [feedback, setFeedback] = useState('')
  useEffect(() => {
    if (!feedback) return
    const timer = window.setTimeout(() => setFeedback(''), 2400)
    return () => window.clearTimeout(timer)
  }, [feedback])

  /** Show a short confirmation or explain when the browser denies clipboard access. */
  async function copy(): Promise<void> {
    try {
      await navigator.clipboard.writeText(profile.profileUrl)
      setFeedback('Link copied')
    } catch {
      setFeedback('Could not copy link')
    }
  }

  return (
    <button type="button" className="cr-share" aria-label={`Copy @${profile.handle}’s TikTok link`} title="Copy TikTok link" onClick={copy}>
      {feedback === 'Link copied' ? <Check size={21} /> : <Forward size={22} />}
      <span role="status">{feedback}</span>
    </button>
  )
}

/** Let touch and keyboard users reveal bios that need more than two lines. */
function Bio({ text }: { text: string }): ReactNode {
  const paragraph = useRef<HTMLParagraphElement>(null)
  const [clipped, setClipped] = useState(false)
  const [open, setOpen] = useState(false)
  useEffect(() => {
    const node = paragraph.current
    if (!node || open) return
    const observer = new ResizeObserver(() => setClipped(node.scrollHeight > node.clientHeight))
    observer.observe(node)
    return () => observer.disconnect()
  }, [open, text])
  return (
    <div className="cr-about">
      <p dir="auto" ref={paragraph} data-open={open}>{text}</p>
      {clipped && <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? 'Less' : 'More'}</button>}
    </div>
  )
}

/** Show the most recent row first. Posts open on TikTok without loading players in the search results. */
function Videos({ match }: { match: CreatorMatch }): ReactNode {
  const [expanded, setExpanded] = useState(false)
  const { videos, videoProvenance } = match
  if (!videos.length) return (
    <p className="cr-no-posts">
      <Grid3X3 size={26} />{videoProvenance ? 'No posts in the last 30 days' : 'Videos unavailable'}
    </p>
  )
  const visible = expanded ? videos : videos.slice(0, COLUMNS)
  const covers = videos.some((video) => video.coverUrl)
  return (
    <>
      <div className={covers ? 'cr-posts' : 'cr-post-list'}>
        {visible.map((video) => <Post key={video.providerVideoId} video={video} />)}
      </div>
      {videos.length > COLUMNS && (
        <button type="button" className="cr-all" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
          {expanded ? <>Show less <ChevronUp size={14} /></> : <>All {videos.length} recent videos <ChevronDown size={14} /></>}
        </button>
      )}
    </>
  )
}

/** Use the caption as a text preview when the cover is unavailable. */
function Post({ video }: { video: VideoSnapshot }): ReactNode {
  const caption = video.caption.trim() || `Video · ${shortDate(video.publishedAt)}`
  const views = compact(video.views)
  const likes = compact(video.likes)
  return (
    <a className="cr-post" href={video.url} target="_blank" rel="noreferrer" title={caption}
      aria-label={`${caption} · ${views} views · ${likes} likes · Open on TikTok`}>
      <ProfileImage url={video.coverUrl}><span dir="auto" className="cr-caption">{caption}</span></ProfileImage>
      <span className="cr-views"><Play size={14} strokeWidth={2.5} />{views}</span>
      <span className="cr-likes"><Heart size={13} />{likes}</span>
    </a>
  )
}

type PanelProps = Pick<CardProps, 'audience' | 'm' | 'busy' | 'onAudience'>

/** A saved country report can be read for free. Only the priced action requests a new one. */
function Audience({ audience, m, busy, onAudience }: PanelProps): ReactNode {
  const stale = audience && Date.now() - Date.parse(audience.provenance.retrievedAt) > DAY
  const observed = audience?.provenance.providerObservedAt
  return (
    <section className="cr-aud" aria-label={`Audience of @${m.profile.handle}`}>
      <div className="cr-aud-head">
        {audience ? (
          <span title={`${humanize(audience.coverage)} coverage. Measured ${observed ? shortDateTime(observed) : audience.measurementWindow ?? 'over an unknown period'}. Fetched ${shortDateTime(audience.provenance.retrievedAt)}.`}>
            {COMPLETENESS_LABEL[audience.completeness] ?? humanize(audience.completeness)}
          </span>
        ) : <p>Check where this creator’s followers live.</p>}
        {stale && <Badge tone="warn">Older than 24 h</Badge>}
        <Button busy={busy === `aud:${m.creatorId}` && 'Checking…'} disabled={!!busy} onClick={() => onAudience(!!audience)}>
          {audience ? 'Refresh' : 'Check'} · {COST.audience} credits
        </Button>
      </div>
      {audience && <AudienceCountries countries={audience.countries} />}
    </section>
  )
}

/** Switch between local snapshots using a per-profile tab list with automatic keyboard activation. */
function ProfileTabs({ m, audience, busy, onAudience }: PanelProps): ReactNode {
  const id = useId()
  const [showAudience, setShowAudience] = useState(() => !!audience && !m.videos.some((video) => video.coverUrl))

  /** Move focus and selection together, wrapping between the two panels. */
  function navigate(event: KeyboardEvent<HTMLDivElement>): void {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return
    event.preventDefault()
    const next = event.key === 'Home' ? false : event.key === 'End' ? true : !showAudience
    setShowAudience(next)
    event.currentTarget.querySelectorAll('button')[Number(next)].focus()
  }

  return (
    <>
      <div className="cr-profile-tabs" role="tablist" aria-label={`@${m.profile.handle} profile`} onKeyDown={navigate}>
        <button type="button" role="tab" id={`${id}-videos`} aria-controls={`${id}-posts`} aria-selected={!showAudience} tabIndex={showAudience ? -1 : 0} onClick={() => setShowAudience(false)}>
          <Grid3X3 size={18} /> Videos
        </button>
        <button type="button" role="tab" id={`${id}-audience`} aria-controls={`${id}-report`} aria-selected={showAudience} tabIndex={showAudience ? 0 : -1} onClick={() => setShowAudience(true)}>
          <Users size={18} /> Audience {audience && <span className="cr-report-dot" aria-label="Report available" role="img" />}
        </button>
      </div>
      <div role="tabpanel" id={`${id}-posts`} aria-labelledby={`${id}-videos`} hidden={showAudience}>
        <Videos match={m} />
      </div>
      <div role="tabpanel" id={`${id}-report`} aria-labelledby={`${id}-audience`} hidden={!showAudience}>
        <Audience m={m} audience={audience} busy={busy} onAudience={onAudience} />
      </div>
    </>
  )
}

/** Keep profile totals separate from the recent sample used for campaign ranking. */
export default function CreatorProfile({ m, source, audience, saved, full, busy, onToggle, onRefresh, onAudience }: CardProps): ReactNode {
  const p = m.profile
  const b = m.scoreBreakdown
  const fit = `Keyword coverage ${pct(b.keywordCoverage)} (${b.matchedKeywords.join(', ') || 'none matched'} of ${b.keywords.length}). ER component ${b.erComponent.toFixed(2)}. ${b.formula} · ${m.scoreVersion}`
  const sample = m.sampleSize > 0 ? `Videos with full stats from the last 30 days · ${shortDate(m.sampleFrom)} – ${shortDate(m.sampleTo)}` : 'No videos with full stats in the last 30 days'
  const updated = [
    `Profile ${shortDateTime(p.provenance.retrievedAt)}${p.provenance.isCached ? ' (cache)' : ''}`,
    m.videoProvenance ? `videos ${shortDateTime(m.videoProvenance.retrievedAt)}${m.videoProvenance.isCached ? ' (cache)' : ''}` : 'videos unavailable',
  ].join(' · ')
  return (
    <li className="cr-profile" aria-label={`@${p.handle}`}>
      <header className="cr-profile-head">
        <img src={tiktok} width="23" height="25" alt="TikTok" />
        <h3 title={p.displayName}>
          <span dir="auto">{p.displayName}</span>
          {p.verified && <BadgeCheck role="img" aria-label="Verified" size={18} fill="#20d5ec" stroke="#111" />}
        </h3>
        <ProfileLink profile={p} />
      </header>
      <a className="cr-identity" href={p.profileUrl} target="_blank" rel="noreferrer">
        <span className="cr-ava" style={{ background: `hsl(${hue(p.handle)} 38% 30%)` }} aria-hidden>
          <ProfileImage url={p.avatarUrl}>{initials(p.displayName) || initials(p.handle)}</ProfileImage>
        </span>
        <span>@{p.handle}</span>
      </a>
      <div className="cr-reason">
        <strong title={fit}>{m.contentFitScore.toFixed(0)}/100 fit</strong>
        {source && <a href={source.url} target="_blank" rel="noreferrer">
          Watch matching video <ArrowUpRight size={13} aria-hidden />
        </a>}
        {m.matchedDirections.length > 0 && <span>Found via {m.matchedDirections.join(' · ')}</span>}
        {m.videos.length > 0 && <span>{m.videos.length} {m.videos.length === 1 ? 'post' : 'posts'} sampled · Latest {shortDate(m.videos[0].publishedAt)}</span>}
      </div>
      <Stats className="cr-counts" label="Followers and 30-day medians" items={[
        ['Median views', compact(m.medianViews)],
        ['Followers', compact(p.followerCount)],
        ['Engagement', pct(m.medianEr)],
      ]} />
      <div className="cr-actions">
        <a href={p.profileUrl} target="_blank" rel="noreferrer" aria-label={`View @${p.handle} on TikTok`}>View profile <ArrowUpRight size={16} /></a>
        <Button
          aria-pressed={saved}
          aria-label={saved ? `Remove @${p.handle} from shortlist` : `Add @${p.handle} to shortlist`}
          disabled={!!busy || (!saved && full)}
          title={!saved && full ? 'The shortlist holds 3 creators' : undefined}
          onClick={onToggle}
          icon={<Star size={16} fill={saved ? 'currentColor' : 'none'} />}
        >
          {saved ? 'Shortlisted' : 'Shortlist'}
        </Button>
      </div>
      {p.bio && <Bio text={p.bio} />}
      <ProfileTabs m={m} audience={audience} busy={busy} onAudience={onAudience} />
      <Notices compact items={creatorNotices(m)} />
      <details className="tool-options"><summary>Match details</summary>
        <footer className="cr-insights">
          <div className="cr-score">
            <div className="cr-fit" title={fit}>
              <span>Fit <b>{m.contentFitScore.toFixed(0)}</b></span>
              <meter min={0} max={100} value={m.contentFitScore} aria-label="Content fit score out of 100" aria-description={fit} />
            </div>
            <div className="cr-sample">
              <span><b>{compact(p.followingCount)}</b> following</span>
              <span><b>{compact(p.likeCount)}</b> likes</span>
              <span title={sample}><b>{m.sampleSize}</b> {m.sampleSize === 1 ? 'video' : 'videos'}</span>
            </div>
          </div>
          {b.activeWeeks != null && <p className="cr-small">
            Active in {b.activeWeeks} {b.activeWeeks === 1 ? 'week' : 'weeks'} over the last 30 days.
            {b.matchedKeywords.length > 0 && ` Matched terms include ${b.matchedKeywords.join(', ')}.`}
            {b.contactSignal && ' Bio includes a contact or collaboration cue.'}
          </p>}
          <div className="cr-foot">
            <span title={updated}>Updated <time>{shortDateTime(m.videoProvenance?.retrievedAt ?? p.provenance.retrievedAt)}</time></span>
            <Button icon={<RefreshCw size={13} />} busy={busy === `metrics:${m.creatorId}` && 'Refreshing…'} disabled={!!busy} onClick={onRefresh}>
              Metrics · {COST.refresh} credits
            </Button>
          </div>
        </footer>
      </details>
    </li>
  )
}
