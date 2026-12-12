import type { ComponentType } from 'react'
import { ArrowLeft } from 'lucide-react'
import type { Project } from '../api/types'
import { getProjectApi } from '../api/client'
import type { ProjectState } from '../projects/useProject'
import { MockTag } from '../common/ui'
import { budget, creators, marketing, plan, video, type Summary } from './summary'
import Creators from '../creators/Creators'
import Plan from '../campaigns/Plan'
import Budget from '../creators/Budget'
import Video from '../videos/Video'
import Marketing from '../campaigns/Marketing'

export interface Section {
  id: string
  title: string
  desc: string
  /** Derive the card figures from the saved project; null while it is not loaded. */
  summary(project: Project | null): Summary
  Body: ComponentType<{ project: Project; reload(): Promise<void> }>
}

// Order = card slots in engine.ts: on wide screens the pyramid right of the block, read left to right. The brief lives in the central block, the invitation draft in Creators.
export const SECTIONS: Section[] = [
  { id: 'creators', title: 'Creators', desc: 'Find TikTok creators on live data, check their audience, build a shortlist and draft the invitation.', summary: creators, Body: Creators },
  { id: 'plan', title: 'Content plan', desc: 'A 7-day content calendar: what each creator posts, when, and with which script.', summary: plan, Body: Plan },
  { id: 'budget', title: 'Budget', desc: 'Creator rates, reserve and what is left, in EUR.', summary: budget, Body: Budget },
  { id: 'video', title: 'Video', desc: 'Idea research, a three-scene template and a real MP4.', summary: video, Body: Video },
  { id: 'marketing', title: 'Marketing', desc: 'Release marketing: channels, timing and results.', summary: marketing, Body: Marketing },
]

/** The same page for the card (mini) and for the open section. */
export function SectionPage({ sec, index, mini, landed, onBack, project, data }: { sec: Section; index: number; mini?: boolean; landed?: boolean; onBack?: () => void; project?: ProjectState; data?: Project | null }) {
  const { tiles, peek } = sec.summary(data ?? project?.project ?? null)
  return (
    <div className="sec">
      <header className="hero">
        <div className="hero-body">
          <span className="num" aria-hidden>
            {String(index + 1).padStart(2, '0')}
          </span>
          <span className="cat" aria-hidden>
            AKV—{String(index + 1).padStart(3, '0')}
          </span>
          <button type="button" className="back mini-hide" onClick={onBack} tabIndex={mini ? -1 : 0}>
            <ArrowLeft size={15} /> Board
          </button>
          <p className="kicker mini-hide">
            <b>{String(index + 1).padStart(2, '0')}</b> / {String(SECTIONS.length).padStart(2, '0')} · {sec.title}
          </p>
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
            {getProjectApi().mode === 'mock' && (
              <p className="mock-note">
                <MockTag /> Mock mode: data is generated in this browser, nothing is sent to TikTok or the backend.
              </p>
            )}
            {project.project ? (
              <sec.Body project={project.project} reload={project.reload} />
            ) : project.error ? (
              <p className="err" role="alert">
                {project.error}
              </p>
            ) : (
              <p className="muted">Loading the project…</p>
            )}
          </div>
        )}
      </main>
    </div>
  )
}
