import { useState, type ReactNode } from 'react'
import {
  ArrowUpRight, ChartNoAxesCombined, Clapperboard, FileText, FlaskConical, Focus, FolderOpen,
  Handshake, HeartHandshake, MapPin, Megaphone, MessagesSquare, MousePointerClick, Newspaper,
  Repeat2, Rocket, RotateCcw, Sprout, Target, type LucideIcon,
} from 'lucide-react'
import type { MarketingStrategy, Project } from '../api/types'
import { isMusic } from '../briefs/promotion'
import { euro } from '../common/format'
import { Button, ChoiceChip, Section } from '../common/ui'
import { CopyText, Generate, type WorkspaceProps } from './controls'
import { SmartLinks } from './SmartLinks'

/** Highlight a stage of the proposed posting sequence without assigning a date. */
function Stage({ Icon, title, detail }: { Icon: LucideIcon; title: string; detail: string }): ReactNode {
  return <li>
    <div><Icon size={20} aria-hidden /></div>
    <h3>{title}</h3>
    <p>{detail}</p>
  </li>
}

/** Pair a short strategy label with the corresponding saved recommendation. */
function Tactic({ Icon, title, detail }: { Icon: LucideIcon; title: string; detail: string }): ReactNode {
  return <div className="mk-tactic">
    <Icon size={17} aria-hidden /><div><strong>{title}</strong><p>{detail}</p></div>
  </div>
}

/** Keep budget arithmetic and stage labels outside the generated text. */
export function Strategy(props: WorkspaceProps & { openCopy(): void }): ReactNode {
  const { project, data } = props
  const plan = data.plan?.strategy
  const budget = project.budget
  return <div className="mk-plan">
    <header className="mk-position">
      <span className="label"><Focus size={16} aria-hidden />{plan ? 'Positioning' : 'Where to start'}</span>
      <p>{plan?.positioning ?? project.brief?.actions?.marketing ?? project.brief?.freeText}</p>
      {plan && <Button onClick={props.openCopy}>View captions and pitches <ArrowUpRight size={15} aria-hidden /></Button>}
      <Target className="mk-target" strokeWidth={0.75} aria-hidden />
    </header>
    {(!plan || data.plan?.canUpdateFromTrends) && <Generate {...props} />}
    {plan && <>
      <section className="mk-sequence">
        <h2 className="dr-h">What to post</h2>
        <ol>
          <Stage Icon={Clapperboard} title="First post" detail={plan.before} />
          <Stage Icon={Rocket} title="Launch" detail={plan.launch} />
          <Stage Icon={Repeat2} title="Follow-up" detail={plan.followUp} />
        </ol>
      </section>
      <div className="mk-plan-columns">
        <section>
          <h2 className="dr-h"><FlaskConical size={18} aria-hidden />Channel experiment</h2>
          <Tactic Icon={Sprout} title="Organic test" detail={plan.organic} />
          <Tactic Icon={Megaphone} title="Paid variant" detail={plan.paid} />
          <Tactic Icon={ChartNoAxesCombined} title="Decision rule" detail={plan.measurement} />
          {budget && <div className="mk-plan-budget">
            <strong>{euro(budget.remainingMinor)}</strong>
            <span>Remaining after reserve and known creator fees{budget.unknownRates > 0 && ` · ${budget.unknownRates} creator rates still unknown`}. No spending is scheduled.</span>
          </div>}
        </section>
        <section>
          <h2 className="dr-h"><HeartHandshake size={19} aria-hidden />Bring viewers back</h2>
          <Tactic Icon={MessagesSquare} title="Fan participation" detail={plan.participation} />
          <Tactic Icon={MapPin} title="Grassroots idea" detail={plan.grassroots} />
          <Tactic Icon={MousePointerClick} title="Next step" detail={plan.conversion} />
          <div className="mk-plan-cta"><span className="label">Call to action</span><p dir="auto">{plan.cta}</p></div>
        </section>
      </div>
    </>}
  </div>
}

const formats = [
  ['Social caption', FileText], ['Ad copy', Megaphone], ['Call to action', MousePointerClick],
  ['Collaboration pitch', Handshake], ['Press release', Newspaper], ['Press kit', FolderOpen],
] as const
type CopyFormat = typeof formats[number][0]

/** Keep each format's edits independent while this tab is open. */
function CopyEditor({ project, plan }: { project: Project; plan: MarketingStrategy }): ReactNode {
  const title = [project.artist, project.title].filter(Boolean).join(' — ')
  const [selected, setSelected] = useState<CopyFormat>('Social caption')
  const [edits, setEdits] = useState<Partial<Record<CopyFormat, string>>>({})
  const items: Record<CopyFormat, string> = {
    'Press kit': [title, project.brief!.genre, plan.positioning, plan.press, project.sourceUrl].filter(Boolean).join('\n\n'),
    'Press release': [title, plan.press, plan.positioning, project.sourceUrl].filter(Boolean).join('\n\n'),
    'Collaboration pitch': [title, plan.pitch, project.sourceUrl].filter(Boolean).join('\n\n'),
    'Ad copy': [plan.ad, title, plan.cta].join('\n'),
    'Social caption': [plan.caption, title, plan.cta].join('\n'),
    'Call to action': plan.cta,
  }
  const text = edits[selected] ?? items[selected]
  return <Section title="Post copy">
    <div className="mk-formats choice-row" role="radiogroup" aria-label="Copy type">
      {formats.map(([name, Icon]) => <ChoiceChip key={name} group="copy-type" value={name}
        selected={selected === name} choose={() => setSelected(name)}>
        <Icon size={16} aria-hidden />{name}
      </ChoiceChip>)}
    </div>
    <div className="mk-composer">
      <div className="cr-run">
        <label htmlFor="mk-copy">{selected}</label>
        {text !== items[selected] && <span className="label">Edited</span>}
        <span className="cr-small">{text.length} characters</span>
      </div>
      <textarea id="mk-copy" rows={6} value={text} onChange={event => setEdits({ ...edits, [selected]: event.target.value })} />
      <div className="cr-run">
        <CopyText text={text} />
        <Button icon={<RotateCcw size={14} aria-hidden />} disabled={text === items[selected]}
          onClick={() => setEdits({ ...edits, [selected]: items[selected] })}>Restore original</Button>
        <span className="cr-small">Copy your edits before leaving this tab.</span>
      </div>
    </div>
    <p className="cr-small">For a pitch to a specific outlet, open an inspected page in Where to share.</p>
  </Section>
}

/** Build drafts from saved copy and keep listening links available before generation. */
export function PromotionKit(props: WorkspaceProps): ReactNode {
  const { project, data } = props
  return <>
    {data.plan ? <CopyEditor project={project} plan={data.plan.strategy} /> : <Generate {...props} />}
    {isMusic(project.brief) && <SmartLinks {...props} />}
  </>
}
