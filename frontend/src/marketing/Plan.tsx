import { useState, type ReactNode } from 'react'
import type { TrendSearch } from '../api/types'
import { isMusic } from '../briefs/promotion'
import { compact, euro, pct, shortDate } from '../common/format'
import { Button, Field, Section } from '../common/ui'
import { CopyText, Generate, ResearchLinks, type EvidenceNavigation, type WorkspaceProps } from './controls'
import { postCount, repeatedTags, sampleFor, trendLabel } from './insights'
import { SmartLinks } from './SmartLinks'

/** Present independent recommendations without implying confirmed campaign activity. */
function Steps({ rows }: { rows: [string, string][] }): ReactNode {
  return <div className="cr-grid">{rows.map(([title, detail]) =>
    <article key={title} className="cr-card"><span className="label">{title}</span><p>{detail}</p></article>)}</div>
}

/** Keep budget arithmetic and stage labels outside the generated text. */
export function Strategy(props: WorkspaceProps): ReactNode {
  const { project, data } = props
  const plan = data.plan?.strategy
  const budget = project.budget
  return <>
    <div className="mk-tip">
      <span className="label">{plan ? 'Positioning' : 'Where to start'}</span>
      <p>{plan?.positioning ?? project.brief?.actions?.marketing ?? project.brief?.freeText}</p>
    </div>
    {(!plan || data.plan?.canUpdateFromTrends) && <Generate {...props} />}
    {plan && <>
      <Section title="What to post">
        <Steps rows={[['First post', plan.before], ['Launch', plan.launch], ['Follow-up', plan.followUp]]} />
      </Section>
      <Section title="Channel experiment">
        <Steps rows={[['Organic test', plan.organic], ['Paid variant', plan.paid], ['Decision rule', plan.measurement]]} />
        {budget && <p className="cr-small">Remaining after reserve and known creator fees · {euro(budget.remainingMinor)}
          {budget.unknownRates > 0 && ` · ${budget.unknownRates} creator rates still unknown`}. No spending is scheduled.</p>}
      </Section>
      <Section title="Bring viewers back">
        <Steps rows={[['Fan participation', plan.participation], ['Grassroots idea', plan.grassroots], ['Next step', plan.conversion]]} />
      </Section>
    </>}
  </>
}

/** Separate proposed audiences from same-revision creator and video observations. */
export function Audience(props: WorkspaceProps & EvidenceNavigation & { openTrends(source: TrendSearch['source']): void }): ReactNode {
  const { project, data } = props
  const plan = data.plan?.strategy
  const brief = project.brief!
  const sample = sampleFor(project)
  const comparisons = data.opportunities.filter(page => page.tactics.length)
  const labels = [...new Set(comparisons.flatMap(page => page.tactics.map(tactic => tactic.label)))]
  const profiles = new Map(project.searches.filter(search => search.briefRevisionId === brief.id)
    .flatMap(run => run.matches.map(match => [match.creatorId, match.profile.handle] as const)))
  const observations = project.audiences.filter(row => profiles.has(row.creatorId)).slice(0, 6)
  return <>
    <Section title="Who might be interested">
      <div className="cr-filters">{[...brief.targetCountries, ...brief.languages].map((value, index) => <span key={index}>{value}</span>)}</div>
      {plan ? <>
        <p>{plan.geography}</p>
        <div className="cr-grid">{plan.audiences.map(audience => <article className="cr-card" key={audience.listeners}>
          <strong>{audience.listeners}</strong>
          <p>{audience.motivation}</p><p><span className="label">Channel</span> · {audience.channel}</p>
          <p className="mk-quote">{audience.hook}</p>
        </article>)}</div>
      </> : <Generate {...props} />}
    </Section>
    {!!comparisons.length && <Section title="Campaign comparisons">
      <p className="cr-small">Terms mentioned on inspected public pages. Read the excerpts to check how each tactic was used.</p>
      <div className="cr-filters">{labels.map(label => <span key={label}>
        {label} · {comparisons.filter(page => page.tactics.some(tactic => tactic.label === label)).length}/{comparisons.length} pages
      </span>)}</div>
      <div className="cr-grid">{comparisons.map(page => <article key={page.captureId} className="cr-card">
        <a href={page.url} target="_blank" rel="noreferrer">{page.title}</a>
        <span className="cr-small">{page.channel} · {shortDate(page.observedAt)}</span>
        {page.tactics.map(tactic => <details key={tactic.label}><summary>{tactic.label}</summary>
          <p className="mk-quote">{tactic.excerpt}</p></details>)}
      </article>)}</div>
    </Section>}
    <Section title="Saved TikTok evidence">
      {data.trends.map(row => {
        const tags = repeatedTags(row.videos).slice(0, 3)
        return <div className="mk-create" key={row.id}>
          <div>
            <strong>{trendLabel(row.search)}</strong>
            <p className="cr-small">{postCount(row.videos.length)} · {shortDate(row.retrievedAt)} · ScrapeCreators</p>
            {!!tags.length && <p>{tags.map(([tag]) => tag).join(' ')}</p>}
          </div>
          <Button onClick={() => props.openTrends(row.search.source)}>
            {row.search.source === 'feed' ? 'View feed' : 'View topic'}
          </Button>
        </div>
      })}
      {sample.size > 0 && <>
        <p className="cr-small">Video and Creators · {sample.size} videos · {shortDate(sample.date!)} · Repeated tags in this sample do not establish a market trend.</p>
        <div className="cr-filters">{sample.tags.map(([tag, count]) => <span key={tag}>{tag} · {count} videos</span>)}</div>
        {sample.references.map(video => <a href={video.url} key={video.url} target="_blank" rel="noreferrer">
          {video.caption.slice(0, 110) || 'Reference video'} · {compact(video.views)} views
        </a>)}
      </>}
      {!sample.size && !data.trends.some(row => row.videos.length) &&
        <p className="muted">No videos saved for this brief. Explore a topic or run a search in Video or Creators.</p>}
      <div className="cr-run">
        <Button variant="primary" onClick={() => props.openTrends('topic')}>Explore TikTok trends</Button>
        <ResearchLinks navigate={props.navigate} />
      </div>
      {observations.length > 0 && <>
        <p className="cr-small">Estimated country shares for matched creators. These describe creator audiences only.</p>
        {observations.map(row => <div key={row.creatorId} className="cr-run">
          <strong>@{profiles.get(row.creatorId)}</strong>
          {row.countries.slice(0, 4).map(country => <span key={country.countryCode}>{country.countryCode} · {pct(country.share)}</span>)}
          <span className="cr-small">{shortDate(row.provenance.retrievedAt)}{row.provenance.isStale && ' · Stale'}</span>
        </div>)}
      </>}
    </Section>
  </>
}

/** Assemble an editable press kit from saved facts and validated generated writing. */
export function PromotionKit(props: WorkspaceProps): ReactNode {
  const { project, data } = props
  const plan = data.plan?.strategy
  const title = [project.artist, project.title].filter(Boolean).join(' — ')
  const [selected, setSelected] = useState('Social caption')
  const [edits, setEdits] = useState<Record<string, string>>({})
  const items: Record<string, string> = plan ? {
    'Press kit': [title, project.brief!.genre, plan.positioning, plan.press, project.sourceUrl].filter(Boolean).join('\n\n'),
    'Press release': [title, plan.press, plan.positioning, project.sourceUrl].filter(Boolean).join('\n\n'),
    'Collaboration pitch': [title, plan.pitch, project.sourceUrl].filter(Boolean).join('\n\n'),
    'Ad copy': [plan.ad, title, plan.cta].join('\n'),
    'Social caption': [plan.caption, title, plan.cta].join('\n'),
    'Call to action': plan.cta,
  } : {}
  const text = edits[selected] ?? items[selected]
  return <>
    {plan ? <Section title="Post copy">
      <select aria-label="Copy type" value={selected} onChange={event => setSelected(event.target.value)}>
        {Object.keys(items).map(name => <option key={name}>{name}</option>)}
      </select>
      <Field label={selected}><textarea rows={7} value={text} onChange={event => setEdits({ ...edits, [selected]: event.target.value })} /></Field>
      <div className="cr-run"><CopyText text={text} /><Button onClick={() => setEdits({ ...edits, [selected]: items[selected] })}>Restore original</Button>
        <span className="cr-small">Copy edits before leaving this tab. The saved plan stays unchanged.</span></div>
      <p className="cr-small">For an outlet-specific draft, open an inspected page in Opportunities.</p>
    </Section> : <Generate {...props} />}
    {isMusic(project.brief) && <SmartLinks {...props} />}
  </>
}
