import { useState, type ReactNode } from 'react'
import { LockKeyhole, Pencil, RefreshCw, Sparkles } from 'lucide-react'
import { getApiClient, type CampaignAction } from '../api/client'
import type { CampaignResult, CampaignRun, PlanItem, PlanOptions, Project, VideoScript } from '../api/types'
import { errorText } from '../api/errors'
import { compact, shortDateTime } from '../common/format'
import { Badge, Empty, Button, ErrorText, Section, Select, Loading } from '../common/ui'
import { planDate } from './planning'
import { PlanSetup } from './PlanSetup'
import { PostEditor } from './PostEditor'

type Props = { project: Project; reload(): Promise<void> }

/** Generate sequential batches from one explicit action, with a resumable draft after each. */
export default function Plan({ project, reload }: Props): ReactNode {
  const [runId, setRunId] = useState<string | null>(null)
  const [progress, setProgress] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [editing, setEditing] = useState(false)
  const [postId, setPostId] = useState<string | null>(null)
  const run = project.campaigns.find(c => c.id === runId) ?? project.campaigns[0]
  const busy = !!progress
  const api = getApiClient()

  /** Re-read persisted state after failures as well, so completed batches remain accessible. */
  async function execute(start: () => Promise<CampaignRun>, label: string, generating = false): Promise<void> {
    if (busy) return
    setProgress(label)
    setError(null)
    try {
      let next = await start()
      setRunId(next.id)
      if (generating) setPostId(null)
      while (next.status === 'DRAFT' && next.result) {
        const done = next.result.planItems.length
        setProgress(`Writing scripts · ${done} of ${next.result.targetPosts} saved`)
        const batch = await api.updateCampaign(project.id, next, { operation: 'continueCampaign' })
        if (!batch.result || batch.result.planItems.length <= done) throw new Error('The saved plan did not advance.')
        next = batch
      }
      setEditing(false)
    } catch (reason) {
      setError(errorText(reason))
    } finally {
      await reload()
      setProgress('')
    }
  }

  /** Route one explicit post action to the currently displayed revision. */
  function update(action: CampaignAction): void {
    const labels = {
      saveCampaignPost: 'Saving post…', regenerateCampaignPost: 'Writing a new script…',
      refreshCampaignPost: 'Fetching published results…', continueCampaign: 'Continuing the plan…',
    }
    void execute(() => api.updateCampaign(project.id, run, action), labels[action.operation])
  }

  if (!project.brief) return <Empty title="Save a brief to start planning" />
  const current = run?.result?.briefRevisionId === project.brief.id
  const result = run?.result
  return (
    <div className="cr pl-workspace">
      <details className="pl-configuration" open={!result}>
        <summary>{result ? 'Create another plan' : 'Your posting schedule'}</summary>
        {project.brief.actions?.plan && <p>{project.brief.actions.plan}</p>}
        <PlanSetup project={project} disabled={busy || editing} generate={(id: string | null, settings: PlanOptions) =>
          void execute(() => api.generateCampaign(project.id, id, settings), 'Writing the strategy and first scripts…', true)} />
      </details>
      {!editing && <ErrorText>{error}</ErrorText>}
      {busy && <p className="cr-run" role="status"><span className="thinking-orb" /> {progress}</p>}
      {run && <>
        {(project.campaigns.length > 1 || (result && (!current || !result.options))) && <section className="cr-run" aria-label="Plan version">
          <Select aria-label="Plan history" value={run.id} disabled={busy || editing}
            onChange={id => { setRunId(id); setPostId(null); setError(null) }}
            options={project.campaigns.map((c, i) => ({
              value: c.id, label: `${i ? 'Previous · ' : ''}${shortDateTime(c.createdAt)} · ${c.result?.options?.goal ?? c.status}`,
            }))} />
          <Badge tone={run.status === 'OLLAMA' ? 'ok' : 'warn'}>{run.status === 'OLLAMA' ? 'Ready' : run.status}</Badge>
          {result && !current && <Badge tone="warn">Older brief</Badge>}
          {result && !result.options && <Badge>Archived calendar</Badge>}
        </section>}
        {run.status === 'RUNNING' && <Loading label="Generating the plan" lines={1} />}
        {run.status === 'FAILED' && <ErrorText>{run.error || 'Generation failed.'}</ErrorText>}
        {result && <>
          <Strategy result={result} project={project} />
          {run.status === 'DRAFT' && <div className="cr-run">
            <span>{result.planItems.length} of {result.targetPosts} scripts saved</span>
            {current && <Button disabled={busy} onClick={() => update({ operation: 'continueCampaign' })}>Continue plan</Button>}
          </div>}
          <Calendar result={result} project={project} postId={postId} choose={id => { setPostId(id); setError(null) }}
            editable={!!result.options && current && run.status === 'OLLAMA'} busy={busy} editing={editing}
            edit={value => { setEditing(value); setError(null) }} update={update} error={editing ? error : null} />
          {result.assumptions.length > 0 && <details className="cr-small">
            <summary>Planning assumptions</summary>
            <ul className="pl-list">{result.assumptions.map(a => <li key={a}>{a}</li>)}</ul>
          </details>}
        </>}
      </>}
    </div>
  )
}

/** Describe the actual saved sources and separate observed comparisons from the proposal. */
function Strategy({ result, project }: { result: CampaignResult; project: Project }): ReactNode {
  const { options, learning } = result
  const source = project.searches.find(s => s.id === result.searchRunId)
  const recipient = source?.matches.find(m => m.creatorId === result.invitationCreatorId)
  const research = project.ideaResearchRuns.find(r => r.id === options?.researchRunId)
  return (
    <section className="pl-ai" aria-label="Strategy">
      <p className="pl-ai-head"><Sparkles size={14} aria-hidden /> Strategy <span className="pl-ai-src">{options?.goal}</span></p>
      <p className="pl-strategy">{result.strategy}</p>
      <details><summary>Plan details</summary>
        {options && <p className="cr-small">{options.stage} · {options.format} · {options.minutesPerPost} min per video · {options.postsPerWeek} per week{options.resources && ` · ${options.resources}`}</p>}
        <p className="cr-small">Brief{result.marketingUsed && ' · Marketing strategy'}{research && ` · Video research “${research.queries.join(', ')}”`}{source && ` · Creator search “${source.query}”`}</p>
        {learning && <p>Test another {learning.direction.toLowerCase()} video. “{learning.task}” led on {learning.metric.toLowerCase()} among {learning.sampleSize} posts from one account measured at {learning.ageHours}–{learning.ageHours + 1} hours.</p>}
        {recipient && <p className="cr-small">The draft invitation for @{recipient.profile.handle} is in Creators.</p>}
      </details>
    </section>
  )
}

interface CalendarProps {
  result: CampaignResult
  project: Project
  postId: string | null
  choose(id: string): void
  editable: boolean
  busy: boolean
  editing: boolean
  edit(value: boolean): void
  update(action: CampaignAction): void
  error: string | null
}

/** Use the date range for empty days and the saved IDs for all script selections. */
function Calendar(props: CalendarProps): ReactNode {
  const { result, project, busy, editing, postId, choose } = props
  const source = project.searches.find(s => s.id === result.searchRunId)
  const first = result.options?.startDate ?? result.planItems[0]?.date
  const length = result.options?.days ?? result.planItems.length
  const active = result.planItems.find(p => postId && p.scriptId === postId) ?? result.planItems.find(p => p.scriptId)
  const script = result.videoScripts.find(s => s.id === active?.scriptId)
  const today = new Date().toLocaleDateString('sv-SE')
  const published = result.planItems.filter(p => p.status === 'Published').length
  return (
    <Section title={`${length} days · ${published} published`} className="pl-calendar">
      <ol className="pl-cal-grid" aria-label="Plan calendar">
        {Array.from({ length }, (_, offset) => {
          const item = result.planItems.find(p => p.dayOffset === offset)
          const date = planDate(first, offset)
          const who = source?.matches.find(m => m.creatorId === item?.creatorId)
          const id = item?.scriptId
          const content = <>
            <span className="pl-cal-head">
              <time dateTime={date}>{new Date(date + 'T00:00:00Z').toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' })}</time>
              {item?.locked && <LockKeyhole size={13} aria-label="Locked" />}
            </span>
            {item ? <>
              {item.direction && <span className="pl-direction">{item.direction}</span>}
              <span className="pl-cal-task">{item.task}</span>
              {who && <span className="pl-who">@{who.profile.handle}</span>}
              {item.status && <Badge tone={item.status === 'Published' ? 'ok' : item.status === 'Recorded' ? 'info' : 'muted'}>{item.status}</Badge>}
            </> : <span className="cr-small">Open</span>}
          </>
          return <li key={date} className={date === today ? 'is-today' : ''}>
            {id ? <button type="button" className="pl-cal-cell" disabled={busy || editing} aria-pressed={id === active?.scriptId}
              onClick={() => { choose(id); document.getElementById('plan-post')?.scrollIntoView({ block: 'nearest' }) }}>{content}</button>
              : <div className={`pl-cal-cell${item ? '' : ' is-free'}`}>{content}</div>}
          </li>
        })}
      </ol>
      {active && script && <Post key={`${active.scriptId}-${result.revision}`} {...props} item={active} script={script} />}
    </Section>
  )
}

/** Show only references bound to this plan and this post's saved evidence. */
function Post(props: CalendarProps & { item: PlanItem; script: VideoScript }): ReactNode {
  const { item, script, result, project, editable, update, editing, edit, busy, error } = props
  const search = project.searches.find(s => s.id === result.searchRunId)
  const research = project.ideaResearchRuns.find(r => r.id === result.options?.researchRunId)
  const refs = [...(search?.references ?? []), ...(search?.matches.flatMap(m => m.videos) ?? [])]
    .filter(v => v.provenance && script.evidenceIds.includes(v.provenance.snapshotId))
  const ideas = research?.data?.ideas.filter(idea => idea.id === item.researchIdeaId) ?? []
  const videos = new Map([...refs, ...ideas.flatMap(i => i.referenceVideos)].map(v => [v.providerVideoId, v]))
  const observed = item.observation
  const published = item.status === 'Published'
  return (
    <article id="plan-post" className="cr-card pl-script">
      <header className="cr-run">
        <Badge>{item.date}</Badge><strong>{item.task}</strong>
        {editable && !editing && <>
          {(!published || !item.videoUrl) && <Button disabled={busy} icon={<Pencil size={13} />} onClick={() => edit(true)}>{published ? 'Link video' : 'Edit post'}</Button>}
          {!published && !item.locked && <Button disabled={busy} icon={<Sparkles size={13} />}
            onClick={() => update({ operation: 'regenerateCampaignPost', scriptId: script.id })}>Rewrite this post</Button>}
        </>}
      </header>
      {editing && result.options ? <>
        <PostEditor busy={busy} item={item} script={script} options={result.options} cancel={() => edit(false)}
          save={value => update({ operation: 'saveCampaignPost', scriptId: script.id, edit: value })} />
        <ErrorText>{error}</ErrorText>
      </> : <>
        <div className="pl-story">
          <div>
            <p className="label">Opening</p><p className="pl-hook">{script.hook}</p>
            {script.alternateHook && <p className="pl-alt">Or try “{script.alternateHook}”</p>}
            <ol className="pl-shots">{script.shots.map((shot, i) => <li key={i}>{shot}</li>)}</ol>
          </div>
          <div className="pl-notes">
            <div><p className="label">Caption</p><p>{script.caption}</p></div>
            {script.cta && <div><p className="label">Call to action</p><p>{script.cta}</p></div>}
            {script.hypothesis && <div><p className="label">Test · {item.metric}</p><p>{script.hypothesis}</p>
              {item.metric && !['Video views', 'Comments per view'].includes(item.metric) && <p className="cr-small">Check this goal separately in your analytics. Public results compare video views.</p>}
            </div>}
          </div>
        </div>
        {videos.size > 0 && <details className="pl-ev cr-small">
          <summary>Video references ({videos.size})</summary>
          {Array.from(videos.values()).map(v => <p key={v.providerVideoId}><a href={v.url} target="_blank" rel="noreferrer">{v.caption?.slice(0, 100) || v.providerVideoId}</a></p>)}
        </details>}
        {item.videoUrl && <div className="cr-run pl-ev">
          <a target="_blank" rel="noreferrer" href={item.videoUrl}>Published video</a>
          {editable && <Button icon={<RefreshCw size={13} />} disabled={busy} onClick={() => update({ operation: 'refreshCampaignPost', scriptId: script.id })}>
            {observed ? 'Refresh' : 'Fetch'} results · 1 TikTok credit
          </Button>}
        </div>}
        {item.videoUrl && !item.creatorId && <p className="cr-small">For a comparison, check at least two posts from this account at the same age in hours, for example between 24 and 25 hours after posting.</p>}
        {observed && <div className="cr-run">
          <span>{compact(observed.views)} views</span><span>{compact(observed.likes)} likes</span>
          <span>{compact(observed.comments)} comments</span><span>{compact(observed.shares)} shares</span>
          <span className="cr-small">Checked {shortDateTime(observed.observedAt)} · {Math.floor((Date.parse(observed.observedAt) - Date.parse(observed.publishedAt)) / 3600000)} hours after posting</span>
        </div>}
      </>}
    </article>
  )
}
