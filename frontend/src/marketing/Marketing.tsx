import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { ChartColumn, CircleAlert, CircleCheck, ClipboardList, PenLine, Search, Send, TrendingUp, UsersRound, X } from 'lucide-react'
import { DomainError, getApiClient } from '../api/client'
import type { MarketingAction, MarketingWorkspace, Project, TrendSearch } from '../api/types'
import { TERMINAL_BROWSER_STATES } from '../browser/contracts'
import { Button, Empty, ErrorText, Loading, ToolButtons } from '../common/ui'
import { refreshQuota } from '../integrations/quota'
import type { EvidenceNavigation } from './controls'
import { Opportunities, type ResultsView } from './Opportunities'
import { searchStatus } from './insights'
import { Audience, PromotionKit, Strategy } from './Plan'
import { Performance } from './Performance'
import { Trends } from './Trends'
import './marketing.css'

const tabs = [
  { id: 'Opportunities', label: 'Where to share', Icon: Send },
  { id: 'TikTok trends', label: 'TikTok trends', Icon: TrendingUp },
  { id: 'Strategy', label: 'Promotion plan', Icon: ClipboardList },
  { id: 'Audience', label: 'Who to reach', Icon: UsersRound },
  { id: 'Promotion kit', label: 'Captions and pitches', Icon: PenLine },
  { id: 'Performance', label: 'My results', Icon: ChartColumn },
] as const
type Tab = typeof tabs[number]['id']

type Notice = ReturnType<typeof searchStatus> & { jobId?: string }
const confirmations = {
  generate: 'Plan saved', trends: 'TikTok sample saved', placement: 'Placement saved',
  result: 'Results saved', publish: 'Smart link published', disable: 'Smart link disabled',
}

/** Mount above the transformed board so feedback stays centered in the viewport. */
function MarketingToast({ notice, dismiss, show }: {
  notice: Notice
  dismiss(): void
  show(jobId: string): void
}): ReactNode {
  const [paused, setPaused] = useState(false)
  useEffect(() => {
    if (paused) return
    const timer = window.setTimeout(dismiss, notice.jobId ? 4500 : 2800)
    return () => window.clearTimeout(timer)
  }, [notice, paused, dismiss])
  const Icon = notice.tone === 'ok' ? CircleCheck : notice.tone === 'info' ? Search : CircleAlert
  const { jobId } = notice
  return createPortal(<div className="mk-toast" data-tone={notice.tone}
    onMouseEnter={() => setPaused(true)} onMouseLeave={() => setPaused(false)}
    onFocus={() => setPaused(true)} onBlur={() => setPaused(false)}>
    <Icon size={20} aria-hidden />
    <div>
      <div role="status">{notice.text}</div>
      {jobId && <button type="button" onClick={() => show(jobId)}>
        {notice.tone === 'info' ? 'View progress' : 'View results'}
      </button>}
    </div>
    <button type="button" aria-label="Dismiss notification" onClick={dismiss}><X size={16} aria-hidden /></button>
  </div>, document.body)
}

/** Mount only after board navigation. Reads never initiate model or discovery operations. */
export default function Marketing({ project, navigate }: EvidenceNavigation & { project: Project }): ReactNode {
  const [api] = useState(getApiClient)
  const [tab, setTab] = useState<Tab>('Strategy')
  const [trendSource, setTrendSource] = useState<TrendSearch['source'] | null>(null)
  const [data, setData] = useState<MarketingWorkspace | null>(null)
  const [busy, setBusy] = useState<MarketingAction['action'] | null>(null)
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)
  const [notice, setNotice] = useState<Notice | null>(null)
  const dismiss = useCallback((): void => setNotice(null), [])
  const [view, setView] = useState<ResultsView | null>(null)
  const revision = project.brief?.id
  const sequence = useRef(0)
  const writing = useRef(false)
  const trendsButton = useRef<HTMLButtonElement>(null)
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
          const completed = active && next.searches.find(row => row.jobId === active.jobId)
          if (completed && TERMINAL_BROWSER_STATES.has(completed.status)) {
            setNotice({ ...searchStatus(completed), jobId: completed.jobId })
          }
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
    setNotice(null)
    setError('')
    try {
      const next = await api.marketing(project.id, revision, action)
      setData(next)
      if (action.action === 'discover') {
        const row = next.searches.find(item => item.requestKey === action.key)
        if (!row) throw new DomainError('INVALID_RESPONSE', 'The submitted search is missing from recent searches.')
        setView({ jobId: row.jobId })
        setNotice({ ...searchStatus(row), jobId: row.jobId })
      } else {
        setNotice({ text: confirmations[action.action], tone: 'ok' })
      }
      return true
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'The action failed.')
      return false
    } finally {
      if (action.action === 'trends') void refreshQuota()
      writing.current = false
      setBusy(null)
    }
  }

  /** Clear transient feedback and show a specific search only when requested. */
  function selectTab(next: Tab, results: ResultsView | null = null): void {
    setTab(next)
    setNotice(null)
    setView(results)
  }

  /** Bring the trend controls into view from a lower section without sending a request. */
  function openTrends(source: TrendSearch['source']): void {
    setTrendSource(source)
    selectTab('TikTok trends')
    trendsButton.current?.focus({ preventScroll: true })
    trendsButton.current?.scrollIntoView({ block: 'start' })
  }

  if (!revision) return <Empty title="Save a brief first">Add a link to get started.</Empty>
  const props = data && { project, data, busy, save, refresh: () => setRefresh(count => count + 1) }
  return <div className="cr mk">
    <ToolButtons label="Marketing tools" tools={tabs} active={tab} onSelect={selectTab}
      buttonRefs={{ 'TikTok trends': trendsButton }} />
    {error && <div className="cr-run"><ErrorText>{error}</ErrorText><Button disabled={!!busy} onClick={() => setRefresh(count => count + 1)}>Refresh saved data</Button></div>}
    {notice && <MarketingToast notice={notice} dismiss={dismiss} show={jobId => selectTab('Opportunities', { jobId })} />}
    {!data && !error && <Loading label="Loading marketing tools" />}
    {props && <>
      {tab === 'Opportunities' && <Opportunities {...props} view={view} setView={setView} openTrends={() => openTrends('topic')} />}
      {data?.trendWarning && <p role="status" className="cr-small">A saved TikTok sample could not be read. Try the search again later.</p>}
      {tab === 'TikTok trends' && <Trends key={props.data.trends[0]?.id ?? 'draft'} {...props} navigate={navigate}
        source={trendSource ?? props.data.trends[0]?.search.source ?? 'topic'} setSource={setTrendSource} />}
      {tab === 'Strategy' && <Strategy {...props} />}
      {tab === 'Audience' && <Audience {...props} navigate={navigate} openTrends={openTrends} />}
      {tab === 'Promotion kit' && <PromotionKit {...props} />}
      {tab === 'Performance' && <Performance {...props} />}
    </>}
  </div>
}
