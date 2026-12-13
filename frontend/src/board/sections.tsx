import { lazy, Suspense, type ComponentType, type ReactNode } from 'react'
import { ArrowUpRight, BookOpen, Link2 } from 'lucide-react'
import type { BriefRevision, BriefSection, Project, ReleaseBrief } from '../api/types'
import type { ProjectState } from '../projects/useProject'
import { budget, creators, marketing, plan, video, type Summary } from './summary'
import Creators from '../creators/Creators'
import Budget, { Planner } from '../creators/Budget'
import { CampaignBudget } from '../creators/budget/CampaignBudget'
import { Button, Loading } from '../common/ui'
import { signedIn } from '../sessions/persist'
import { HeroArt } from './HeroArt'
import { FadeText } from './FadeText'

const Plan = lazy(() => import('../campaigns/Plan'))
const Video = lazy(() => import('../videos/Video'))
const Marketing = lazy(() => import('../marketing/Marketing'))

export interface Section {
  id: BriefSection
  title: string
  desc: string
  guide: {
    title: string
    reason: string
    steps: [string, string]
  }
  /** Derive the card figures from the saved project; null while it is not loaded. */
  summary(project: Project | null, brief?: ReleaseBrief | BriefRevision | null): Summary
  Body: ComponentType<{ project: Project; reload(): Promise<void>; accept(project: Project): void; navigate(id: BriefSection): void; onPlanFocused?(): void }>
}

// Order = card slots in engine.ts: on wide screens the pyramid right of the block, read left to right. The brief lives in the central block, the invitation draft in Creators.
export const SECTIONS: Section[] = [
  {
    id: 'creators', title: 'Creators', desc: 'Find TikTok creators who reach your audience.',
    guide: {
      title: 'No creator matches yet',
      reason: 'Creator search uses the markets in your brief. Profiles appear after you run a search.',
      steps: ['Choose video topics and set filters for reach and activity.', 'Check the credit cost, run a search and shortlist creators.'],
    },
    summary: creators, Body: Creators,
  },
  {
    id: 'plan', title: 'Content plan', desc: 'Choose what to film and when to post.',
    guide: {
      title: 'No posts scheduled yet',
      reason: 'Your brief supplies a start date and a post idea. The calendar fills in when you generate a plan.',
      steps: ['Pick a goal and decide how often to post.', 'Generate a plan for 7, 14 or 30 days, then edit the scripts.'],
    },
    summary: plan,
    Body: ({ project, reload, onPlanFocused }) => <Suspense fallback={<Loading label="Loading content plan" />}><Plan project={project} reload={reload} onPlanFocused={onPlanFocused} /></Suspense>,
  },
  {
    id: 'budget', title: 'Budget', desc: 'Plan your spending and compare creator fees.',
    guide: {
      title: 'No budget estimate yet',
      reason: 'The first estimate uses the markets, post count and production costs proposed in your brief.',
      steps: ['Review the estimate and set aside a reserve.', 'Split the rest between creators, ads, production and promotion.'],
    },
    summary: budget, Body: Budget,
  },
  {
    id: 'video', title: 'Video', desc: 'Turn a script into a 15-second video.',
    guide: {
      title: 'No video concepts yet',
      reason: 'The first concept comes from your brief. Scenes appear when you build a video from a script or idea.',
      steps: ['Choose a script from your plan or research TikTok ideas.', 'Preview the scenes, adjust the text and export your video.'],
    },
    summary: video,
    Body: ({ project, reload }) => <Suspense fallback={<Loading label="Loading video tools" />}><Video project={project} reload={reload} /></Suspense>,
  },
  {
    id: 'marketing', title: 'Marketing', desc: 'Find places to share your work and track pitches.',
    guide: {
      title: 'No promotion channels yet',
      reason: 'Channel suggestions depend on the audience and target markets in your brief.',
      steps: ['Choose a channel and market, then find places to pitch.', 'Review each outlet, prepare a pitch and track replies.'],
    },
    summary: marketing,
    Body: ({ project, navigate }) => <Suspense fallback={<Loading label="Loading marketing tools" />}><Marketing project={project} navigate={navigate} /></Suspense>,
  },
]

/** Explain what populates this section without starting a project or a provider request. */
function QuickGuide({ guide, onAddLink }: { guide: Section['guide']; onAddLink?(): void }): ReactNode {
  return (
    <section className="quick-guide" aria-label="Quick guide">
      <h2>{guide.title}</h2>
      <p>{guide.reason}</p>
      <h3 className="label">How it works</h3>
      <ol>
        <li>{onAddLink ? 'Paste a link to create your brief.' : 'Choose New project in the sidebar and paste a link to create a brief.'}
          {!signedIn() && ' Sign in to save it.'}</li>
        {guide.steps.map((step: string): ReactNode => <li key={step}>{step}</li>)}
      </ol>
      {onAddLink && <Button variant="primary" icon={<Link2 size={17} aria-hidden />} onClick={onAddLink}>Add a link</Button>}
    </section>
  )
}

/** The same page for the card (mini) and for the open section. */
export function SectionPage({ sec, mini, landed, navigate, project, data, projectId, brief, preview, onAddLink, onPlanFocused }: {
  sec: Section
  mini?: boolean
  landed?: boolean
  navigate?(id: BriefSection): void
  project?: ProjectState
  data?: Project | null
  projectId?: string | null
  brief?: ReleaseBrief | BriefRevision | null
  preview: boolean
  onAddLink?(): void
  onPlanFocused?(): void
}): ReactNode {
  const summary = preview ? null : sec.summary(data ?? project?.project ?? null, brief)
  return (
    <div className="sec">
      <header className="hero">
        {mini && <HeroArt section={sec.id} card />}
        <HeroArt key={sec.id} section={sec.id} />
        <div className="hero-body">
          {preview && <div className="mini-hide preview-label"><BookOpen size={16} aria-hidden /> Quick guide</div>}
          <h1 className="sec-h1">{sec.title}</h1>
          <p className="desc mini-hide">{sec.desc}</p>
          {summary && <dl className="tiles mini-hide">
            {summary.tiles.map(([k, v]) => (
              <div key={k}>
                <dt>{k}</dt>
                <dd>{v}</dd>
              </div>
            ))}
          </dl>}
        </div>
        <div className="ext">
          {mini && (summary ? (
            <div className="peek">
              <strong><FadeText slot={`${sec.id}-title`} text={summary.peek[0]} /></strong>
              <span><FadeText slot={`${sec.id}-text`} text={summary.peek[1]} order={1} /></span>
            </div>
          ) : (
            <div className="peek preview-peek">
              <p>{sec.desc}</p>
              <div>Quick guide <ArrowUpRight size={28} aria-hidden /></div>
            </div>
          ))}
        </div>
      </header>
      <main className="page-main">
        {landed && project && navigate && (
          <div className="page-content">
            {preview ? (
              <QuickGuide guide={sec.guide} onAddLink={onAddLink} />
            ) : project.project && project.project.id === projectId ? (
              <>
                <CampaignBudget project={project.project} section={sec.id} />
                <sec.Body key={project.project.brief?.id ?? projectId} project={project.project} reload={project.reload} accept={project.accept} navigate={navigate} onPlanFocused={onPlanFocused} />
              </>
            ) : project.error ? (
              <p className="err" role="alert">
                {project.error}
              </p>
            ) : projectId ? (
              <Loading label="Loading the project" />
            ) : brief?.actions && sec.id === 'budget' ? (
              <Planner key={`${brief.budgetMinor}-${brief.reserveBps}`} brief={brief} />
            ) : brief?.actions ? (
              <section className="cr" aria-label="Brief recommendation">
                <p>{brief.actions[sec.id]}</p>
                <p className="muted">Sign in to save this brief and use the {sec.title} tools.</p>
              </section>
            ) : <p className="muted">Paste a link to create your brief.</p>}
          </div>
        )}
      </main>
    </div>
  )
}
