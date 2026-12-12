import { useState, type ReactNode } from 'react'
import { Sparkles } from 'lucide-react'
import type { PlanOptions, Project } from '../api/types'
import { isMusic } from '../briefs/promotion'
import { shortDateTime } from '../common/format'
import { Button, Field } from '../common/ui'
import { planResearch, planSources, postCount } from './planning'

interface Props {
  project: Project
  disabled: boolean
  generate(searchId: string | null, settings: PlanOptions): void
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
  const available = (!searchId || selected) && (!config.researchRunId || research.some(r => r.id === config.researchRunId))

  /** Keep all unrelated preferences when one control changes. */
  function change<K extends keyof PlanOptions>(key: K, value: PlanOptions[K]): void {
    setConfig(prev => ({ ...prev, [key]: value }))
  }

  return (
    <form onSubmit={e => {
      e.preventDefault()
      if (available && !disabled) generate(searchId, { ...config, collaborations: !!selected?.recipients.length && config.collaborations })
    }}>
      <fieldset className="pl-setup" disabled={disabled}>
        <details className="tool-options">
          <summary>Adjust schedule and goals</summary>
          <div className="pl-options">
            <div className="pl-fields">
              <Field label="Primary goal">
                <select value={config.goal} onChange={e => change('goal', e.target.value as PlanOptions['goal'])}>
                  <option value="Release">{music ? 'Promote a release' : 'Launch a series'}</option>
                  <option value="Discovery">Grow views</option>
                  <option value="Community">Start conversations</option>
                  <option value="Followers">Grow followers</option>
                  <option value="Conversion">Drive clicks</option>
                </select>
              </Field>
              <Field label="Account stage">
                <select value={config.stage} onChange={e => change('stage', e.target.value as PlanOptions['stage'])}>
                  {['Starting out', 'Growing', 'Launching'].map(v => <option key={v}>{v}</option>)}
                </select>
              </Field>
              <Field label="Video format">
                <select value={config.format} onChange={e => change('format', e.target.value as PlanOptions['format'])}>
                  {['Flexible', 'On camera', 'Faceless', 'Voiceover', 'Animation'].map(v => <option key={v}>{v}</option>)}
                </select>
              </Field>
              <Field label="First day">
                <input type="date" required min="0001-01-01" max="9999-12-31" value={config.startDate ?? ''} onChange={e => change('startDate', e.target.value)} />
              </Field>
              <Field label="Plan length">
                <select value={config.days} onChange={e => change('days', Number(e.target.value) as PlanOptions['days'])}>
                  {[7, 14, 30].map(v => <option key={v} value={v}>{v} days</option>)}
                </select>
              </Field>
              <Field label="Posts per week">
                <select value={config.postsPerWeek} onChange={e => change('postsPerWeek', Number(e.target.value))}>
                  {[1, 2, 3, 4, 5, 6, 7].map(v => <option key={v}>{v}</option>)}
                </select>
              </Field>
              <Field label="Minutes per video">
                <input type="number" min={5} max={240} required value={config.minutesPerPost || ''} onChange={e => change('minutesPerPost', Number(e.target.value))} />
              </Field>
            </div>
            <Field label="Available equipment and creative limits">
              <input placeholder="Phone, daylight, one location, no paid assets…" maxLength={300} value={config.resources}
                onChange={e => change('resources', e.target.value)} />
            </Field>
            <div className="pl-fields">
              {(research.length > 0 || config.researchRunId) && <Field label="Video research">
                <select value={config.researchRunId ?? ''} onChange={e => change('researchRunId', e.target.value || null)}>
                  {config.researchRunId && !research.some(r => r.id === config.researchRunId) &&
                    <option disabled value={config.researchRunId}>Unavailable research</option>}
                  <option value="">Original ideas</option>
                  {research.map(run => <option key={run.id} value={run.id}>{run.queries.join(', ')} · {shortDateTime(run.createdAt)}</option>)}
                </select>
              </Field>}
              {(sources.length > 0 || searchId) && <Field label="Creator research">
                <select value={searchId ?? ''} onChange={e => { setSearchId(e.target.value || null); change('collaborations', false) }}>
                  {searchId && !selected && <option disabled value={searchId}>Unavailable search</option>}
                  <option value="">No creator search</option>
                  {sources.map(({ search }) => <option key={search.id} value={search.id}>{search.query} · {shortDateTime(search.createdAt)}</option>)}
                </select>
              </Field>}
            </div>
            {selected && <p className="cr-small">Uses saved references and video descriptions from eligible shortlisted creators. Assignments are optional.</p>}
            {!!selected?.recipients.length && <label className="pl-check">
              <input type="checkbox" checked={config.collaborations} onChange={e => change('collaborations', e.target.checked)} />
              Include up to one collaboration per week with {selected.recipients.map(r => '@' + r.handle).join(', ')}
            </label>}
          </div>
        </details>
        {!available && <p className="pl-missing" role="alert">Select a current research source.</p>}
        <div className="cr-run">
          <Button type="submit" disabled={!available || disabled} variant="primary" icon={<Sparkles size={15} />}>
            {`Plan ${count} ${count === 1 ? 'post' : 'posts'} for ${config.days} days`}
          </Button>
        </div>
      </fieldset>
    </form>
  )
}
