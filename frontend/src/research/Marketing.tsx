import { useState, type ReactNode } from 'react'
import type { Project } from '../api/types'
import { BrowserResearch } from '../browser/BrowserResearch'
import { Empty, Field, Section } from '../common/ui'

/** Seed the public search from release metadata without sending the private brief. */
function marketingQuery(project: Project): string {
  const brief = project.brief
  if (!brief) return ''
  const terms = brief.keywords.slice(0, 2)
  const genre = brief.genre.toLowerCase()
  if (!terms.some((term) => term.toLowerCase().includes(genre))) terms.unshift(brief.genre)
  return [project.artist, project.title, ...terms, 'music promotion', ...brief.targetCountries]
    .filter(Boolean).join(' ').slice(0, 2000)
}

/** Research channels and positioning from this brief, with an editable public-source query. */
export default function Marketing({ project }: { project: Project }): ReactNode {
  const brief = project.brief
  const [query, setQuery] = useState(() => marketingQuery(project))
  if (!brief) return <Empty title="A brief comes first">Save a release brief to research marketing channels.</Empty>
  return <div className="cr">
    <Section title="Channel test">
      <p>{brief.actions?.marketing ?? brief.freeText}</p>
      <p className="cr-small">Test markets {brief.targetCountries.join(', ')} · Languages {brief.languages.join(', ')}.</p>
      <p className="muted">Explore positioning, music communities and publication opportunities using public sources. The markets in the brief are proposed targets. Search results need review before they support a campaign decision.</p>
    </Section>
    <Section title="Research public sources">
      <Field label="Marketing research query">
        <input aria-label="Marketing research query" value={query} maxLength={2000}
          onChange={(event): void => setQuery(event.target.value)} />
      </Field>
      <p className="cr-small">Review the query before opening Chromium. The search engine receives this text when you start research.</p>
      <BrowserResearch target={query} projectId={project.id} />
    </Section>
  </div>
}
