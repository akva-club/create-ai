import { useState, type ReactNode } from 'react'
import { CalendarDays, ChevronDown, Clapperboard, Eye, Heart, RotateCcw, SlidersHorizontal, UsersRound } from 'lucide-react'
import type { CreatorFiltersInput } from '../api/types'
import { CountryFlag } from '../common/CountryFlag'
import { compact, countryName } from '../common/format'
import { Button, ChoiceChip } from '../common/ui'

type Thresholds = Omit<CreatorFiltersInput, 'expanded' | 'excludeSeen'>
type Metric = keyof Thresholds

const defaults: Thresholds = {
  activeDays: 14, minPosts: 3, minFollowers: 1000, minViews: 500, minErPercent: 2,
}

const limits = [
  { key: 'activeDays', Icon: CalendarDays, color: 'var(--ok)', label: 'Last post within',
    min: 1, max: 30, presets: [3, 7, defaults.activeDays, 30] },
  { key: 'minPosts', Icon: Clapperboard, color: 'var(--warn)', label: 'Min. posts in 30 days',
    min: 1, max: 10, presets: [1, defaults.minPosts, 5, 7, 10] },
  { key: 'minFollowers', Icon: UsersRound, color: 'var(--info)', label: 'Min. followers',
    min: 0, max: 1_000_000_000, presets: [0, defaults.minFollowers, 5000, 10000] },
  { key: 'minViews', Icon: Eye, color: '#beabf6', label: 'Min. median views',
    min: 0, max: 1_000_000_000, presets: [0, defaults.minViews, 1000, 5000] },
  { key: 'minErPercent', Icon: Heart, color: 'var(--rose)', label: 'Min. engagement (%)',
    min: 0, max: 100, presets: [0, 1, defaults.minErPercent, 5] },
] as const

/** Show units on the presets and keep exact custom amounts in the collapsed summary. */
function amount(key: Metric, value: number | string): string {
  if (value === '') return '—'
  if (Number(value) === 0 && key !== 'activeDays' && key !== 'minPosts') return 'Any'
  if (key === 'activeDays') return `${value} ${Number(value) === 1 ? 'day' : 'days'}`
  if (key === 'minErPercent') return `${value}%`
  return typeof value === 'number' ? compact(String(value)) : value
}

/** Keep one successful form control per threshold and reveal invalid custom edits before submission. */
export default function ActivityFilters({ disabled, markets }: { disabled: boolean; markets: string[] }): ReactNode {
  // Numbers select presets. Strings preserve custom edits, including empty fields, until validation.
  const [values, setValues] = useState<Record<Metric, number | string>>(defaults)
  const changed = limits.some(({ key }) => values[key] !== defaults[key])

  return <details className="cr-limits" onInvalidCapture={event => { event.currentTarget.open = true }}>
    <summary>
      <SlidersHorizontal size={18} aria-hidden />
      <span>Activity &amp; reach</span>
      <span className="cr-limit-summary">
        {limits.map(({ key, Icon, color, label }) => <span key={key} title={label}>
          <Icon size={15} color={color} aria-hidden /><span className="sr-only">{label} </span>{amount(key, values[key])}
        </span>)}
      </span>
      <ChevronDown size={17} aria-hidden />
    </summary>
    <fieldset className="cr-thresholds" disabled={disabled} aria-label="Activity and reach filters">
      <Button className="cr-reset" icon={<RotateCcw size={14} aria-hidden />} disabled={!changed}
        onClick={() => setValues(defaults)}>Reset</Button>
      {limits.map(({ key, Icon, color, label, min, max, presets }) => {
        const value = values[key]
        const custom = typeof value === 'string'
        return <div key={key} className="cr-limit">
          <span className="cr-limit-label"><Icon size={16} color={color} aria-hidden />{label}</span>
          <div className="choice-row">
            <div role="radiogroup" aria-label={label}>
              {presets.map(preset => <ChoiceChip key={preset} group={key} value={preset} selected={value === preset}
                choose={() => setValues({ ...values, [key]: preset })}>
                {amount(key, preset)}
              </ChoiceChip>)}
            </div>
            <input className="cr-custom" type="number" placeholder="Custom"
              aria-label={key === 'activeDays' ? 'Custom days since last post' : `Custom ${label.toLowerCase()}`}
              name={custom ? key : undefined} required={custom} value={custom ? value : ''}
              inputMode={key === 'minErPercent' ? 'decimal' : 'numeric'}
              min={min} max={max} step={key === 'minErPercent' ? 0.1 : 1}
              onChange={event => setValues({ ...values, [key]: event.target.value })} />
          </div>
        </div>
      })}
      <div className="cr-filter-notes">
        <p>Only active, public creators qualify. Engagement requires three posts with complete stats.</p>
        {markets.length > 0 && <div className="cr-markets">
          Target markets
          {markets.map(code => <span key={code} title={countryName(code)}><CountryFlag code={code} />{code}</span>)}
          <span>Check audience countries on each profile.</span>
        </div>}
      </div>
    </fieldset>
  </details>
}
