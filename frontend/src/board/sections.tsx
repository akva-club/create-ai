import type { ComponentType, ReactNode } from 'react'
import { ArrowLeft } from 'lucide-react'
import type { BriefRevision, BriefSection, Project, ReleaseBrief } from '../api/types'
import { ReleaseChat, type ReleaseChatState } from '../intake/ReleaseChat'
import type { ProjectState } from '../projects/useProject'
import { budget, creators, marketing, plan, video, type Summary } from './summary'
import Creators from '../creators/Creators'
import Plan from '../campaigns/Plan'
import Budget from '../creators/Budget'
import { BrowserResearch } from '../browser/BrowserResearch'
import Video from '../videos/Video'

/** Offer separate manual browser research only in the open Marketing section. */
function Marketing({ project }: { project: Project }): ReactNode {
  return <BrowserResearch target={[project.artist, project.title].filter(Boolean).join(' ')} />
}

export interface Section {
  id: BriefSection
  title: string
  desc: string
  /** Derive the card figures from the saved project; null while it is not loaded. */
  summary(project: Project | null, brief?: ReleaseBrief | BriefRevision | null): Summary
  Body?: ComponentType<{ project: Project; reload(): Promise<void> }>
}

// Order = card slots in engine.ts: on wide screens the pyramid right of the block, read left to right. The brief lives in the central block, the invitation draft in Creators.
export const SECTIONS: Section[] = [
  { id: 'creators', title: 'Creators', desc: 'Find TikTok creators on live data, check their audience, build a shortlist and draft the invitation.', summary: creators, Body: Creators },
  { id: 'plan', title: 'Content plan', desc: 'A 7-day content calendar: what each creator posts, when, and with which script.', summary: plan, Body: Plan },
  { id: 'budget', title: 'Budget', desc: 'Creator rates, reserve and what is left, in EUR.', summary: budget, Body: Budget },
  { id: 'video', title: 'Video', desc: 'Explore a concept and research video ideas for the track.', summary: video, Body: Video },
  { id: 'marketing', title: 'Marketing', desc: 'Explore channels, timing and ways to test the release.', summary: marketing, Body: Marketing },
]

/** The same page for the card (mini) and for the open section. */
export function SectionPage({ sec, mini, landed, onBack, project, data, chat, brief }: { sec: Section; mini?: boolean; landed?: boolean; onBack?: () => void; project?: ProjectState; data?: Project | null; chat?: ReleaseChatState; brief?: ReleaseBrief | BriefRevision | null }): ReactNode {
  const { tiles, peek } = sec.summary(data ?? project?.project ?? null, brief)
  return (
    <div className="sec">
      <header className="hero">
        <div className="hero-body">
          <div className="hero-top mini-hide">
            <button type="button" className="back" onClick={onBack} tabIndex={mini ? -1 : 0}>
              <ArrowLeft size={15} /> Board
            </button>
          </div>
          <h1 className="sec-h1">{sec.title}</h1>
          <p className="desc mini-hide">{sec.desc}</p>
          <dl className="tiles">
            {tiles.map(([k, v]) => (
              <div key={k}>
                <dt>{k}</dt>
                <dd>{v}</dd>
              </div>
            ))}
          </dl>
        </div>
        <div className="ext">
          {mini && (
            <div className="peek">
              <strong>{peek[0]}</strong>
              <span>{peek[1]}</span>
            </div>
          )}
        </div>
      </header>
      <main className="page-main">
        {landed && project && (
          <div className="page-content">
            {brief?.actions && <section className="card-guidance">
              <h2 className="label">Suggested next step</h2>
              <p>{brief.actions[sec.id]}</p>
              {chat?.conversation?.result?.brief && <ReleaseChat chat={chat} section={sec.id} label={`Ask about ${sec.title.toLowerCase()} or add details`} />}
            </section>}
            {project.project && sec.Body ? (
              <sec.Body key={project.project.brief?.id} project={project.project} reload={project.reload} />
            ) : project.error ? (
              <p className="err" role="alert">
                {project.error}
              </p>
            ) : !project.project && sec.Body ? (
              <p className="muted">{chat?.conversation?.result?.projectId ? 'Loading the project…' : 'Sign in to use account tools for new releases.'}</p>
            ) : null}
          </div>
        )}
      </main>
    </div>
  )
}
