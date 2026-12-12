import { useState, type ReactNode } from 'react'
import type { DailyResult } from '../api/types'
import { isMusic } from '../briefs/promotion'
import { euro, shortDate } from '../common/format'
import { Button, Field, Section } from '../common/ui'
import type { WorkspaceProps } from './controls'
import { metricKeys, metrics, shiftDay, summarize, type Metric } from './insights'

/** Use a local calendar date, independent of the server time zone. */
function today(): string {
  const now = new Date()
  return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10)
}

/** Present the most recent measured week and a comparable prior window per channel. */
function Report({ results, end, keys }: { results: DailyResult[]; end: string; keys: Metric[] }): ReactNode {
  const start = shiftDay(end, -6)
  const prior = shiftDay(start, -7)
  const rows = results.filter(row => row.day >= start && row.day <= end)
  const channels = [...new Set(rows.map(row => row.channel))]
  const totals = summarize(rows)
  return <Section title="Seven-day report">
    <div className="cr-small">{shortDate(start)} – {shortDate(end)} · {rows.length} entries · {euro(totals.spend)} spent</div>
    <div className="mk-numbers">{keys.map(key => <div key={key}>
      <span className="label">{metrics[key]}</span><strong>{totals.totals[key]?.toLocaleString('en') ?? '—'}</strong>
    </div>)}</div>
    {keys.includes('listeners') && <>
      <p className="cr-small">Totals include reported values only. Missing observations are shown as a dash. Cost per listener requires listener counts on every reported day.</p>
      <div className="cr-grid">{channels.map(channel => {
        const current = rows.filter(row => row.channel === channel)
        const previous = results.filter(row => row.channel === channel && row.day >= prior && row.day < start)
        const now = summarize(current)
        const last = summarize(previous)
        const comparable = current.length === 7 && previous.length === 7 && now.cost !== null && last.cost !== null
        const advice = comparable
          ? now.cost! < last.cost! ? 'Lower cost than last week. Repeat the test before increasing spend.'
            : now.cost! > last.cost! ? 'Higher cost than last week. Try a new hook while holding spend steady.'
              : 'Cost held steady. Change one variable in the next test.'
          : now.totals.clicks && now.totals.listeners === 0 ? 'Clicks without new listeners. Check the listening link and call to action.'
            : 'Complete two weeks of daily spend and listener counts to compare costs.'
        return <article className="cr-card" key={channel}>
          <strong>{channel}</strong>
          <span>{euro(now.spend)} · {now.totals.listeners ?? '—'} new listeners</span>
          <p>Cost per listener · {euro(now.cost)}</p>
          <span className="cr-small">Prior week · {euro(last.cost)} · {previous.length}/7 days reported</span>
          <p>{advice}</p>
        </article>
      })}</div>
    </>}
  </Section>
}

/** Keep observed smart-link requests separate from user-reported conversion data. */
export function Performance({ project, data, busy, save, refresh }: WorkspaceProps): ReactNode {
  const keys = !isMusic(project.brief)
    ? metricKeys.filter(key => !['listeners', 'soundUses', 'playlistAdds'].includes(key)) : metricKeys
  const [day, setDay] = useState(today)
  const [channel, setChannel] = useState('')
  const previous = data.results.find(row => row.day === day && row.channel === channel.trim())
  const [end, setEnd] = useState(data.results[0]?.day ?? today())

  /** Serialize validated whole counts and exact cents. Empty fields stay unknown. */
  async function record(form: HTMLFormElement): Promise<void> {
    const fields = new FormData(form)
    const counts = {} as Record<Metric, number | null>
    for (const key of metricKeys) counts[key] = !fields.get(key) ? null : Number(fields.get(key))
    const result: DailyResult = { action: 'result', day, channel: channel.trim(), spendMinor: Math.round(Number(fields.get('spend')) * 100), ...counts }
    if (await save(result)) setEnd(day)
  }

  return <>
    {data.links.length > 0 && <Section title="Live smart links">
      <div className="cr-grid">{data.links.map(link => <article className="cr-card" key={link.id}>
        <strong>{link.channel} · Brief {link.briefVersion}</strong>
        {link.destinations.map(dest => <p key={dest.service}>{dest.service} · {dest.clicks.toLocaleString('en')} outbound clicks</p>)}
      </article>)}</div>
      <div><Button onClick={refresh} disabled={!!busy}>Refresh clicks</Button></div>
      <p className="cr-small">All-time requests for active links may include repeat visits and bots. They do not measure streams.</p>
    </Section>}
    {data.plan && <div className="mk-tip">
      <span className="label">Decision rule from your strategy</span>
      <p>{data.plan.strategy.measurement}</p>
    </div>}
    {data.results.length > 0 && <>
      <Field label="Week ending" narrow><input type="date" max={today()} value={end} onChange={event => { if (event.target.value) setEnd(event.target.value) }} /></Field>
      <Report results={data.results} end={end} keys={keys} />
    </>}
    <Section title="Log daily results">
      <p className="cr-small">Enter one channel’s daily increments from your analytics. Leave unknown counts blank. A matching day and channel updates the existing entry.</p>
      <form className="mk-stack" onSubmit={event => { event.preventDefault(); void record(event.currentTarget) }}>
        <div className="mk-pair">
          <Field label="Channel"><input required maxLength={80} value={channel} list="mk-channels" placeholder="TikTok organic" onChange={event => setChannel(event.target.value)} /></Field>
          <datalist id="mk-channels">{[...new Set([...data.results, ...data.links].map(row => row.channel))].map(name => <option key={name}>{name}</option>)}</datalist>
          <Field label="Date"><input type="date" value={day} max={today()} required onChange={event => setDay(event.target.value)} /></Field>
        </div>
        <div className="mk-counts" key={previous ? previous.day + previous.channel : 'new'}>
          <Field label="Spend in EUR"><input name="spend" type="number" step="0.01" min="0" max="1000000" required defaultValue={(previous?.spendMinor ?? 0) / 100} /></Field>
          {keys.map(key => <Field label={metrics[key]} key={key}>
            <input name={key} type="number" step="1" min="0" max="2147483647" defaultValue={previous?.[key] ?? ''} placeholder="—" />
          </Field>)}
        </div>
        <div><Button type="submit" variant="primary" disabled={!!busy || !channel.trim()}>{previous ? 'Update entry' : 'Save results'}</Button></div>
      </form>
    </Section>
    {!!data.results.length && <details><summary>Reported days ({data.results.length})</summary>
      {data.results.map(row => <div key={row.day + row.channel} className="mk-search-row">
        <span>{shortDate(row.day)} · {row.channel} · {euro(row.spendMinor)}</span>
        <Button onClick={() => { setChannel(row.channel); setDay(row.day); setEnd(row.day) }}>Review entry</Button>
      </div>)}
    </details>}
  </>
}
