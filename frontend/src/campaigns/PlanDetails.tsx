import type { ReactNode } from 'react'
import {
  CalendarDays, CalendarRange, ChartNoAxesCombined, Clapperboard, Clock3, FileText,
  Lightbulb, Megaphone, Rocket, Search, Target, UsersRound,
} from 'lucide-react'
import type { CampaignResult, CampaignRun, Project } from '../api/types'
import { shortDateTime } from '../common/format'
import { Badge } from '../common/ui'
import { planDate, planPeriod } from './planning'

interface Props {
  result: CampaignResult
  project: Project
  run: CampaignRun
  current: boolean
}

const dates = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' })

/** Show the selected version's schedule and sources, even when the project brief has changed. */
export function PlanDetails({ result, project, run, current }: Props): ReactNode {
  const { options, learning, targetPosts } = result
  const period = planPeriod(result)
  const source = project.searches.find(s => s.id === result.searchRunId)
  const recipient = source?.matches.find(m => m.creatorId === result.invitationCreatorId)
  const research = project.ideaResearchRuns.find(r => r.id === options?.researchRunId)
  return (
    <section className="pl-details" aria-label="Plan details">
      <header className="pl-heading">
        <h2><CalendarRange size={20} aria-hidden /> Plan details</h2>
        <div className="pl-badges">
          <Badge status={run.status} tone={run.status === 'DRAFT' ? 'warn' : undefined}>{run.status === 'OLLAMA' ? 'Ready' : run.status}</Badge>
          {!current && <Badge tone="warn">Older brief</Badge>}
          {!options && <Badge>Archived calendar</Badge>}
        </div>
        {period && <p className="pl-period">
          {dates.formatRange(new Date(period.first), new Date(planDate(period.first, period.length - 1)))}
          {targetPosts != null && <span>{targetPosts} {targetPosts === 1 ? 'post' : 'posts'}</span>}
        </p>}
      </header>
      <div className="pl-strategy">
        <h3 className="label">Strategy</h3>
        <p>{result.strategy}</p>
      </div>
      {options && <dl className="pl-facts">
        <div><dt><Target aria-hidden />Primary goal</dt><dd>{options.goal}</dd></div>
        <div><dt><Rocket aria-hidden />Account stage</dt><dd>{options.stage}</dd></div>
        <div><dt><Clapperboard aria-hidden />Video format</dt><dd>{options.format}</dd></div>
        <div><dt><CalendarDays aria-hidden />Per week</dt><dd>{options.postsPerWeek} {options.postsPerWeek === 1 ? 'post' : 'posts'}</dd></div>
        <div><dt><Clock3 aria-hidden />Per video</dt><dd>{options.minutesPerPost} min</dd></div>
      </dl>}
      {options?.resources && <p><span className="label">Equipment and limits</span> {options.resources}</p>}
      {learning && <div className="pl-learning">
        <ChartNoAxesCombined size={18} aria-hidden />
        <p>Test another {learning.direction.toLowerCase()} video. “{learning.task}” led on {learning.metric.toLowerCase()} among {learning.sampleSize} posts from one account measured at {learning.ageHours}–{learning.ageHours + 1} hours.</p>
      </div>}
      {recipient && <p>The draft invitation for @{recipient.profile.handle} is in Creators.</p>}
      <footer className="pl-sources">
        <span className="label">Based on</span>
        <ul aria-label="Plan sources">
          <li><FileText aria-hidden />Brief</li>
          {result.marketingUsed && <li><Megaphone aria-hidden />Marketing strategy</li>}
          {options?.researchRunId && <li><Search aria-hidden />Video research{research && ` “${research.queries.join(', ')}”`}</li>}
          {result.searchRunId && <li><UsersRound aria-hidden />Creator search{source && ` “${source.query}”`}</li>}
        </ul>
        <time dateTime={run.createdAt}>Created {shortDateTime(run.createdAt)}</time>
      </footer>
    </section>
  )
}

/** Keep each saved assumption visible, with its supporting sentences below the main point. */
export function PlanningAssumptions({ notes }: { notes: string[] }): ReactNode {
  if (!notes.length) return null
  return (
    <section className="pl-assumptions" aria-label="Planning assumptions">
      <header className="pl-heading">
        <h2><Lightbulb size={20} aria-hidden /> Planning assumptions</h2>
      </header>
      <ol>
        {notes.map((note, index) => {
          const [point, ...context] = note.split(/(?<=[.!?])\s+/)
          return <li key={index}>
            <strong>{point}</strong>
            {context.length > 0 && <p>{context.join(' ')}</p>}
          </li>
        })}
      </ol>
    </section>
  )
}
