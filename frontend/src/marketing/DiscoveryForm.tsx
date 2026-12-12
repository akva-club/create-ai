import { useRef, useState, type FormEvent, type ReactNode } from 'react'
import {
  AtSign, Check, Clapperboard, Disc3, Earth, Handshake, ListMusic, Newspaper, Radio,
  Search, Send, Share2, TrendingUp, UsersRound, type LucideIcon,
} from 'lucide-react'
import type { MarketingChannel } from '../api/types'
import { TERMINAL_BROWSER_STATES } from '../browser/contracts'
import { CountryFlag } from '../common/CountryFlag'
import { countryName } from '../common/format'
import { Button, Field, Section } from '../common/ui'
import type { WorkspaceProps } from './controls'
import { channelsFor, queryFor } from './insights'

const icons: Record<MarketingChannel, LucideIcon> = {
  Playlist: ListMusic, Press: Newspaper, Community: UsersRound, Social: Share2,
  Radio, Submissions: Send, Brand: Handshake, Sync: Clapperboard, 'Similar artists': Disc3,
  Trends: TrendingUp, Mentions: AtSign,
}

interface ChoiceProps {
  group: 'channel' | 'market'
  value: string
  selected: boolean
  children: ReactNode
  choose(): void
}

/** Keep native single selection and arrow-key navigation inside each group of tags. */
function Choice({ group, value, selected, children, choose }: ChoiceProps): ReactNode {
  return <label className="mk-choice">
    <input type="radio" name={group} value={value} checked={selected} onChange={choose} />
    {children}
    {selected && <Check className="mk-chosen" size={14} strokeWidth={3} aria-hidden />}
  </label>
}

/** Build an editable public query from the brief and submit only on explicit request. */
export function DiscoveryForm({ project, data, busy, save, openTrends }: WorkspaceProps & { openTrends(): void }): ReactNode {
  const channels = Object.keys(channelsFor(project)) as MarketingChannel[]
  const markets = project.brief!.targetCountries
  const [channel, setChannel] = useState(channels[0])
  const [market, setMarket] = useState(markets[0] ?? '')
  const [target, setTarget] = useState(() => queryFor(project, channel, market))
  const [automatic, setAutomatic] = useState(true)
  const retry = useRef<{ input: string; key: string } | null>(null)
  const active = data.searches.some(row => !TERMINAL_BROWSER_STATES.has(row.status))

  /** A pasted page stays intact when the user changes its channel. */
  function choose(nextChannel: MarketingChannel, nextMarket: string): void {
    setChannel(nextChannel)
    setMarket(nextMarket)
    if (!/^https:\/\//i.test(target.trim())) setTarget(queryFor(project, nextChannel, nextMarket))
  }

  /** Reuse one idempotency key after an uncertain HTTP outcome for an unchanged query. */
  async function search(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault()
    if (busy || active || !target.trim()) return
    const input = JSON.stringify([channel, target, automatic])
    if (retry.current?.input !== input) retry.current = { input, key: crypto.randomUUID() }
    if (await save({ action: 'discover', channel, target, automatic, key: retry.current.key })) retry.current = null
  }

  return <Section className="mk-finder" title="Find opportunities">
    <form className="mk-discover" onSubmit={search}>
      <fieldset>
        <legend className="label">Channel</legend>
        <div className="mk-choices">
          {channels.map(name => {
            const Icon = icons[name]
            return <Choice group="channel" key={name} value={name} selected={name === channel} choose={() => choose(name, market)}>
              <Icon size={17} aria-hidden />{name}
            </Choice>
          })}
        </div>
      </fieldset>
      {channel === 'Trends' && <Button className="mk-trend-link" onClick={openTrends}>Explore TikTok trends</Button>}
      <fieldset>
        <legend className="label">Market</legend>
        <div className="mk-choices mk-markets">
          <Choice group="market" value="" selected={!market} choose={() => choose(channel, '')}>
            <Earth size={18} aria-hidden />Global
          </Choice>
          {markets.map(code => <Choice group="market" key={code} value={code} selected={market === code}
            choose={() => choose(channel, code)}>
            <CountryFlag code={code} /><span className="mk-country">{countryName(code)}</span>
            <span className="mk-code" aria-hidden>{code}</span>
          </Choice>)}
        </div>
      </fieldset>
      <div className="mk-query">
        <Field label="Public search query or HTTPS page">
          <textarea value={target} rows={2} enterKeyHint="search" maxLength={500} required
            onChange={event => setTarget(event.target.value.replace(/[\r\n]+/g, ' '))}
            onKeyDown={event => {
              if (event.key !== 'Enter' || event.nativeEvent.isComposing) return
              event.preventDefault()
              event.currentTarget.form?.requestSubmit()
            }} />
        </Field>
        <Button type="submit" variant="primary" icon={<Search size={17} />} disabled={!!busy || active || !target.trim()}
          busy={(busy === 'discover' || active) && 'Researching…'}>Find opportunities</Button>
      </div>
      <label className="mk-check">
        <input type="checkbox" checked={automatic} onChange={event => setAutomatic(event.target.checked)} />
        Inspect up to three results automatically
      </label>
      {!automatic && <p className="cr-small">Open Chromium after starting the search to choose pages and finish.</p>}
    </form>
  </Section>
}
