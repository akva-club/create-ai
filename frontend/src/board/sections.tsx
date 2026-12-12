import type { ComponentType } from 'react'
import { ArrowLeft } from 'lucide-react'
import type { Project } from '../api/types'
import { getProjectApi } from '../api/client'
import type { ProjectState } from '../projects/useProject'
import { MockTag } from '../common/ui'
import Creators from '../creators/Creators'
import Plan from '../campaigns/Plan'
import Budget from '../creators/Budget'
import Video from '../videos/Video'
import Marketing from '../campaigns/Marketing'

export interface Section {
  id: string
  title: string
  desc: string
  tiles: [string, string][]
  peek: [string, string]
  Body: ComponentType<{ project: Project; reload(): Promise<void> }>
}

// Order = card slots in engine.ts: on wide screens the pyramid right of the block, read left to right. The brief lives in the central block, the invitation draft in Creators.
// shortcut: tiles/peek are static empty states; compute them from Project once data is connected.
export const SECTIONS: Section[] = [
  { id: 'creators', title: 'Creators', desc: 'Find TikTok creators on live data, check their audience, build a shortlist and draft the invitation.', tiles: [['Searches', '0'], ['Latest', '—'], ['Shortlist', '0/3']], peek: ['No searches yet', 'a brief comes first'], Body: Creators },
  { id: 'plan', title: 'Content plan', desc: 'A 7-day content calendar: what each creator posts, when, and with which script.', tiles: [['Days', '0/7'], ['Posts', '0'], ['Scripts', '0/2']], peek: ['No content plan yet', 'missing: brief'], Body: Plan },
  { id: 'budget', title: 'Budget', desc: 'Creator rates, reserve and what is left, in EUR.', tiles: [['Budget', '—'], ['Remaining', '—'], ['Unknown rates', '0']], peek: ['Budget not set', 'it comes from the brief'], Body: Budget },
  { id: 'video', title: 'Video', desc: 'Idea research, a three-scene template and a real MP4.', tiles: [['Research', '0'], ['Templates', '0'], ['Renders', '0']], peek: ['No template yet', 'start with idea research'], Body: Video },
  { id: 'marketing', title: 'Marketing', desc: 'Release marketing: channels, timing and results.', tiles: [['Channels', '0'], ['Scheduled', '0'], ['Results', '—']], peek: ['Nothing planned yet', 'it starts from the brief'], Body: Marketing },
]

/** The same page for the card (mini) and for the open section. */
export function SectionPage({ sec, index, mini, landed, onBack, project }: { sec: Section; index: number; mini?: boolean; landed?: boolean; onBack?: () => void; project?: ProjectState }) {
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
            {sec.tiles.map(([k, v]) => (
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
              <strong>{sec.peek[0]}</strong>
              <span>{sec.peek[1]}</span>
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
