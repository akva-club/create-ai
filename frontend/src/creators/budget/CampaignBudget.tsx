import type { ReactNode } from 'react'
import type { BriefSection, Project } from '../../api/types'
import { euro } from '../../common/format'
import { allocate, draftFor, strategy, summarize } from './planner'
import { Week } from './Expenses'

/** One saved allocation across creator selection, release calendar, production and marketing. */
export function CampaignBudget({ project, section }: { project: Project; section: BriefSection }): ReactNode {
  const b = project.budget
  if (!b?.plan || !project.brief || section === 'budget') return null
  const limits = allocate(b.plan, b.budgetMinor - b.reserveMinor)
  const included = project.shortlist.filter(item => item.included)
  const draft = draftFor(project.brief, project)
  const lines = {
    creators: `${euro(limits.creators)} for creator packages. ${included.length ? 'Included in the plan · ' + included.map(item => '@' + item.handle).join(', ') : 'No creators selected yet.'}`,
    plan: `${euro(b.budgetMinor - b.reserveMinor)} for the launch. ${included.reduce((total, item) => total + item.posts, 0)} creator videos in the budget.`,
    video: limits.production ? `${euro(limits.production)} for filming and editing. Test the hook before booking more footage.` : 'Use a phone, natural light and existing footage. No production spend planned.',
    marketing: `${limits.ads ? euro(limits.ads) + ' for Spark Ads' : 'No paid ads'} · ${euro(limits.promo)} for promo pages. ${limits.ads ? 'Compare clips before backing the stronger cut.' : 'Invite replies and remixes before considering a paid test.'}`,
  }
  return <aside className="bu-context">
    <span className="label">{b.budgetMinor === b.reserveMinor ? 'Organic launch' : strategy(b.plan)} · Campaign budget</span>
    <p>{lines[section]}</p>
    {section === 'plan' && <details><summary>Launch week allocation</summary>
      <Week start={project.brief.startDate} draft={draft} totals={summarize(draft)} />
    </details>}
  </aside>
}
