import type { ComponentType, ReactNode } from 'react'
import { ArrowLeft } from 'lucide-react'
import type { BriefRevision, BriefSection, Project, ReleaseBrief } from '../api/types'
import type { ProjectState } from '../projects/useProject'
import { budget, creators, marketing, plan, video, type Summary } from './summary'
import Creators from '../creators/Creators'
import Plan from '../campaigns/Plan'
import Budget from '../creators/Budget'
import Marketing from '../research/Marketing'
import Video from '../videos/Video'
import { Loading } from '../common/ui'

export interface Section {
  id: BriefSection
  title: string
  desc: string
  /** Derive the card figures from the saved project; null while it is not loaded. */
  summary(project: Project | null, brief?: ReleaseBrief | BriefRevision | null): Summary
  Body: ComponentType<{ project: Project; reload(): Promise<void> }>
}

// Order = card slots in engine.ts: on wide screens the pyramid right of the block, read left to right. The brief lives in the central block, the invitation draft in Creators.
export const SECTIONS: Section[] = [
  { id: 'creators', title: 'Creators', desc: 'Find TikTok creators on live data, check their audience, build a shortlist and draft the invitation.', summary: creators, Body: Creators },
  { id: 'plan', title: 'Content plan', desc: 'A seven-day posting calendar and scripts from the brief, with optional creator evidence.', summary: plan, Body: Plan },
  { id: 'budget', title: 'Budget', desc: 'Creator rates, reserve and what is left, in EUR.', summary: budget, Body: Budget },
  { id: 'video', title: 'Video', desc: 'Explore a concept and research video ideas for the track.', summary: video, Body: Video },
  { id: 'marketing', title: 'Marketing', desc: 'Research positioning, publication channels and market tests for this brief.', summary: marketing, Body: Marketing },
]

/** The same page for the card (mini) and for the open section. */
export function SectionPage({ sec, mini, landed, onBack, project, data, projectId, brief }: { sec: Section; mini?: boolean; landed?: boolean; onBack?: () => void; project?: ProjectState; data?: Project | null; projectId?: string | null; brief?: ReleaseBrief | BriefRevision | null }): ReactNode {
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
          <dl className="tiles mini-hide">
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
            {project.project && project.project.id === projectId ? (
              <sec.Body key={project.project.brief?.id ?? projectId} project={project.project} reload={project.reload} />
            ) : project.error ? (
              <p className="err" role="alert">
                {project.error}
              </p>
            ) : projectId ? (
              <Loading label="Loading the project" />
            ) : brief?.actions ? (
              <section className="cr" aria-label="Brief recommendation">
                <p>{brief.actions[sec.id]}</p>
                <p className="muted">Sign in to save this brief and use the {sec.title} tools.</p>
              </section>
            ) : <p className="muted">Submit a track link to get a release brief.</p>}
          </div>
        )}
      </main>
    </div>
  )
}
