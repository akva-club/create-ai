import type { ComponentType } from 'react'
import { ArrowLeft } from 'lucide-react'
import type { Project } from '../api/types'
import Brief from '../features/Brief'
import Creators from '../features/Creators'
import Plan from '../features/Plan'
import Draft from '../features/Draft'
import Budget from '../features/Budget'
import Video from '../features/Video'

export interface Section {
  id: string
  title: string
  desc: string
  tiles: [string, string][]
  peek: [string, string]
  Body: ComponentType<{ project: Project }>
}

// Порядок = позиції карток навколо центру: верхній ряд зліва направо, потім нижній.
// shortcut: tiles/peek — статичні пусті стани; рахувати з Project, коли підключимо дані.
export const SECTIONS: Section[] = [
  { id: 'brief', title: 'Brief', desc: 'Confirmed release brief: genre, languages, countries, budget and start date.', tiles: [['Version', 'not saved'], ['Genre', '—'], ['Countries', '—']], peek: ['No brief saved yet', 'describe the release in the center field'], Body: Brief },
  { id: 'creators', title: 'Creators', desc: 'Find TikTok creators on live data, check their audience, build a shortlist.', tiles: [['Searches', '0'], ['Latest', '—'], ['Shortlist', '0/3']], peek: ['No searches yet', 'a brief comes first'], Body: Creators },
  { id: 'plan', title: 'Plan', desc: 'A 7-day plan and two scripts from the local model.', tiles: [['Plan', 'none'], ['Readiness', '2 missing'], ['Versions', '0']], peek: ['Plan not generated', 'missing: brief'], Body: Plan },
  { id: 'draft', title: 'Draft', desc: 'Editable invitation draft for a specific creator.', tiles: [['Revisions', '0'], ['Recipients', '0'], ['Latest', '—']], peek: ['No revisions yet', 'the invitation appears after the plan'], Body: Draft },
  { id: 'budget', title: 'Budget', desc: 'Creator rates, reserve and what is left, in EUR.', tiles: [['Budget', '—'], ['Remaining', '—'], ['Unknown rates', '0']], peek: ['Budget not set', 'it comes from the brief'], Body: Budget },
  { id: 'video', title: 'Video', desc: 'Idea research, a three-scene template and a real MP4.', tiles: [['Research', '0'], ['Templates', '0'], ['Renders', '0']], peek: ['No template yet', 'start with idea research'], Body: Video },
]

/** Одна й та сама сторінка для картки (mini) і для відкритого розділу. */
export function SectionPage({ sec, index, mini, landed, onBack }: { sec: Section; index: number; mini?: boolean; landed?: boolean; onBack?: () => void }) {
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
            <b>{String(index + 1).padStart(2, '0')}</b> / 06 · {sec.title}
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
      <main className="page-main">{landed && <div className="page-content">{/* shortcut: розділи отримають Project зі store */}<p className="muted">The {sec.title} section comes next.</p></div>}</main>
    </div>
  )
}
