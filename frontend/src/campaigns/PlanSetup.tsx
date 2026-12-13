import { useState, type ReactNode } from 'react'
import {
  Camera, CameraOff, Clapperboard, Film, MessagesSquare, Mic, MousePointerClick, Music2,
  Rocket, Shuffle, Sparkles, Sprout, TrendingUp, UserPlus, UsersRound, type LucideIcon,
} from 'lucide-react'
import type { PlanOptions, Project } from '../api/types'
import { isMusic } from '../briefs/promotion'
import { shortDateTime } from '../common/format'
import { Button, ChoiceChip, Field } from '../common/ui'
import { planResearch, planSources, postCount } from './planning'

interface Props {
  project: Project
  disabled: boolean
  generate(searchId: string | null, settings: PlanOptions): void
}

/** Give each set of single-choice controls a visible, accessible name. */
function PlanFilter({ label, children }: { label: string; children: ReactNode }): ReactNode {
  return <div className="pl-filter" role="radiogroup" aria-label={label}>
    <span className="label">{label}</span>
    <div className="choice-row">{children}</div>
  </div>
}

/** Configure the author's publishing capacity independently of any creator selection. */
export function PlanSetup({ project, disabled, generate }: Props): ReactNode {
  const brief = project.brief!
  const music = isMusic(brief)
  const previous = project.campaigns.find(c => c.result?.briefRevisionId === brief.id && c.result.options)?.result
  const [config, setConfig] = useState<PlanOptions>(previous?.options ?? {
    goal: music ? 'Release' : brief.promotion === 'other' ? 'Discovery' : 'Followers',
    stage: music ? 'Launching' : 'Growing', format: brief.promotion === 'news' ? 'Voiceover' : 'Flexible',
    days: 7, postsPerWeek: brief.promotion === 'news' ? 5 : 3,
    minutesPerPost: 30, resources: '', startDate: brief.startDate, researchRunId: null, collaborations: false,
  })
  const [searchId, setSearchId] = useState<string | null>(previous?.searchRunId ?? null)
  const sources = planSources(project)
  const selected = sources.find(({ search }) => search.id === searchId)
  const research = planResearch(project)
  const count = postCount(config.days, config.postsPerWeek)
  const missingResearch = !!config.researchRunId && !research.some(r => r.id === config.researchRunId)
  const missingSearch = !!searchId && !selected
  const available = !missingSearch && !missingResearch

  /** Keep all unrelated preferences when one control changes. */
  function change<K extends keyof PlanOptions>(key: K, value: PlanOptions[K]): void {
    setConfig(prev => ({ ...prev, [key]: value }))
  }

  /** Clear the previous shortlist's collaboration setting when changing creator sources. */
  function chooseSearch(id: string | null): void {
    setSearchId(id)
    change('collaborations', false)
  }

  /** Keep each chip bound to its typed setting, including numeric schedule choices. */
  function option<K extends 'goal' | 'stage' | 'format' | 'days' | 'postsPerWeek'>(
    key: K, value: PlanOptions[K], Icon?: LucideIcon, label?: string,
  ): ReactNode {
    return <ChoiceChip key={value} group={key} value={value} selected={config[key] === value} choose={() => change(key, value)}>
      {Icon && <Icon size={17} aria-hidden />}{label ?? value}
    </ChoiceChip>
  }

  return (
    <form onSubmit={e => {
      e.preventDefault()
      if (available && !disabled) generate(searchId, { ...config, collaborations: !!selected?.recipients.length && config.collaborations })
    }}>
      <fieldset className="pl-setup" disabled={disabled}>
        <div className="pl-preferences">
          <PlanFilter label="Primary goal">
            {option('goal', 'Release', music ? Music2 : Clapperboard, music ? 'Promote a release' : 'Launch a series')}
            {option('goal', 'Discovery', TrendingUp, 'Grow views')}
            {option('goal', 'Community', MessagesSquare, 'Start conversations')}
            {option('goal', 'Followers', UserPlus, 'Grow followers')}
            {option('goal', 'Conversion', MousePointerClick, 'Drive clicks')}
          </PlanFilter>
          <PlanFilter label="Account stage">
            {option('stage', 'Starting out', Sprout)}
            {option('stage', 'Growing', UsersRound)}
            {option('stage', 'Launching', Rocket)}
          </PlanFilter>
          <PlanFilter label="Video format">
            {option('format', 'Flexible', Shuffle)}
            {option('format', 'On camera', Camera)}
            {option('format', 'Faceless', CameraOff)}
            {option('format', 'Voiceover', Mic)}
            {option('format', 'Animation', Film)}
          </PlanFilter>
        </div>
        <div className="pl-schedule">
          <PlanFilter label="Plan length">
            {([7, 14, 30] as const).map(days => option('days', days, undefined, days + ' days'))}
          </PlanFilter>
          <PlanFilter label="Posts per week">
            {[1, 2, 3, 4, 5, 6, 7].map(posts => option('postsPerWeek', posts))}
          </PlanFilter>
          <Field label="First day">
            <input type="date" required min="0001-01-01" max="9999-12-31" value={config.startDate ?? ''} onChange={e => change('startDate', e.target.value)} />
          </Field>
          <Field label="Minutes per video">
            <input type="number" min={5} max={240} required value={config.minutesPerPost || ''} onChange={e => change('minutesPerPost', Number(e.target.value))} />
          </Field>
        </div>
        {(research.length > 0 || config.researchRunId) && <PlanFilter label="Video research">
          <ChoiceChip group="research" value="" selected={!config.researchRunId} choose={() => change('researchRunId', null)}>
            Original ideas
          </ChoiceChip>
          {research.map(run => <ChoiceChip key={run.id} group="research" value={run.id} selected={config.researchRunId === run.id}
            choose={() => change('researchRunId', run.id)}>
            {run.queries.join(', ')} · {shortDateTime(run.createdAt)}
          </ChoiceChip>)}
        </PlanFilter>}
        {missingResearch && <p className="pl-missing" role="alert">Previous video research is unavailable. Choose a new source or Original ideas.</p>}
        {(sources.length > 0 || searchId) && <PlanFilter label="Creator research">
          <ChoiceChip group="source" value="" selected={!searchId} choose={() => chooseSearch(null)}>
            No creator search
          </ChoiceChip>
          {sources.map(({ search }) => <ChoiceChip key={search.id} group="source" value={search.id} selected={searchId === search.id}
            choose={() => chooseSearch(search.id)}>
            {search.query} · {shortDateTime(search.createdAt)}
          </ChoiceChip>)}
        </PlanFilter>}
        {selected && <p className="cr-small">Uses saved references and video descriptions from eligible shortlisted creators. Assignments are optional.</p>}
        {!!selected?.recipients.length && <label className="pl-check">
          <input type="checkbox" checked={config.collaborations} onChange={e => change('collaborations', e.target.checked)} />
          Include up to one collaboration per week with {selected.recipients.map(r => '@' + r.handle).join(', ')}
        </label>}
        {missingSearch && <p className="pl-missing" role="alert">Previous creator search is unavailable. Choose a new source or No creator search.</p>}
        <div className="pl-submit">
          <Field label="Available equipment and creative limits">
            <input placeholder="Phone, daylight, one location…" maxLength={300} value={config.resources}
              onChange={e => change('resources', e.target.value)} />
          </Field>
          <Button type="submit" disabled={!available || disabled} variant="primary" icon={<Sparkles size={17} aria-hidden />}>
            {`Plan ${count} ${count === 1 ? 'post' : 'posts'} for ${config.days} days`}
          </Button>
        </div>
      </fieldset>
    </form>
  )
}
