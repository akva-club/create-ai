import { useEffect, useRef, useState, type ReactNode } from 'react'
import { getApiClient } from '../api/client'
import type { MarketingAction, MarketingWorkspace, Project } from '../api/types'
import { TERMINAL_BROWSER_STATES } from '../browser/contracts'
import { Button, Empty, ErrorText, Loading } from '../common/ui'
import { Opportunities } from './Opportunities'
import { Audience, PromotionKit, Strategy } from './Plan'
import { Performance } from './Performance'
import './marketing.css'

const tabs = ['Opportunities', 'Strategy', 'Audience', 'Promotion kit', 'Performance'] as const
type Tab = typeof tabs[number]
const labels: Record<Tab, string> = {
  Strategy: 'Promotion plan', Audience: 'Who to reach', Opportunities: 'Where to share',
  'Promotion kit': 'Captions and pitches', Performance: 'My results',
}

/** Mount only after board navigation. Reads never initiate model or discovery operations. */
export default function Marketing({ project }: { project: Project }): ReactNode {
  const [api] = useState(getApiClient)
  const [tab, setTab] = useState<Tab>('Strategy')
  const [data, setData] = useState<MarketingWorkspace | null>(null)
  const [busy, setBusy] = useState<MarketingAction['action'] | null>(null)
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)
  const [notice, setNotice] = useState('')
  const revision = project.brief?.id
  const sequence = useRef(0)
  const writing = useRef(false)
  const active = data?.searches.find(row => !TERMINAL_BROWSER_STATES.has(row.status))
  useEffect(() => {
    if (!revision || busy || (data && !active && !refresh)) return
    const controller = new AbortController()
    const id = ++sequence.current
    const timer = window.setTimeout(async () => {
      try {
        if (active && data && !refresh) {
          const status = await api.marketingProgress(project.id, revision, active.jobId, controller.signal)
          if (controller.signal.aborted || sequence.current !== id) return
          if (!TERMINAL_BROWSER_STATES.has(status)) {
            setData({ ...data, searches: data.searches.map(row => row.jobId === active.jobId ? { ...row, status } : row) })
            return
          }
        }
        const next = await api.marketing(project.id, revision, undefined, controller.signal)
        if (!controller.signal.aborted && sequence.current === id) {
          setData(next)
          setRefresh(0)
          setError('')
        }
      } catch (reason) {
        if (!controller.signal.aborted && sequence.current === id) setError(reason instanceof Error ? reason.message : 'Marketing could not load.')
      }
    }, data && !refresh ? 3500 : 0)
    return () => { window.clearTimeout(timer); controller.abort() }
  }, [api, project.id, revision, busy, data, active, refresh])

  /** Serialize writes and prevent late search responses from replacing newer state. */
  async function save(action: MarketingAction): Promise<boolean> {
    if (!revision || writing.current) return false
    writing.current = true
    ++sequence.current
    setBusy(action.action)
    setNotice('')
    setError('')
    try {
      setData(await api.marketing(project.id, revision, action))
      setNotice(({ generate: 'Plan saved', discover: 'Search submitted', placement: 'Placement saved', result: 'Results saved', publish: 'Smart link published', disable: 'Smart link disabled' })[action.action])
      return true
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'The action failed.')
      return false
    } finally {
      writing.current = false
      setBusy(null)
    }
  }

  if (!revision) return <Empty title="Save a brief first">Add a link to get started.</Empty>
  const props = data && { project, data, busy, save, refresh: () => setRefresh(count => count + 1) }
  return <div className="cr mk">
    <select className="tool-select" aria-label="Marketing tools" value={tab}
      onChange={event => { setTab(event.target.value as Tab); setNotice('') }}>
      {tabs.map(name =>
        <option key={name} value={name}>{labels[name]}</option>)}
    </select>
    {error && <div className="cr-run"><ErrorText>{error}</ErrorText><Button disabled={!!busy} onClick={() => setRefresh(count => count + 1)}>Refresh saved data</Button></div>}
    {notice && <span className="mk-notice" role="status">{notice}</span>}
    {!data && !error && <Loading label="Loading marketing tools" />}
    {props && <>
      {tab === 'Opportunities' && <Opportunities {...props} />}
      {tab === 'Strategy' && <Strategy {...props} />}
      {tab === 'Audience' && <Audience {...props} />}
      {tab === 'Promotion kit' && <PromotionKit {...props} />}
      {tab === 'Performance' && <Performance {...props} />}
    </>}
  </div>
}
