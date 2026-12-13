import { createContext, useCallback, useContext, useEffect, useEffectEvent, useRef, useState, type ReactNode, type RefObject } from 'react'
import { getApiClient } from '../api/client'
import { DomainError, errorText } from '../api/errors'
import type { Project, TemplateSourceInput, VideoTemplate } from '../api/types'
import { Toast } from '../common/Toast'
import { useExit } from '../common/ui'
import type { ProjectState } from '../projects/useProject'
import { accountKey, chatOfProject, signedIn } from '../sessions/persist'
import { SCENE_NAMES, active, pending, queued, updateProgress, type GenerationState, type VideoProgress } from './progress'

const POLL_MS = 5000

interface BoardVideo {
  projectId: string
  open(onArrival: () => void): void
  reload(): Promise<void>
}

interface VideoActivity {
  rows: VideoProgress[]
  board: RefObject<BoardVideo | null>
  focus: VideoProgress | null
  clearFocus(): void
  show(row: VideoProgress): void
  create(project: Project, source: TemplateSourceInput, title: string): Promise<VideoTemplate>
  track(row: VideoProgress): void
  report(project: Project): void
  delayed(projectId: string): void
}

const Activity = createContext<VideoActivity | null>(null)

/** Share the account's video queue across board, sidebar and section remounts. */
export function useVideoActivity(): VideoActivity {
  const activity = useContext(Activity)
  if (!activity) throw new Error('Video activity is unavailable.')
  return activity
}

/** Restore only saved batches that still belong to this account's project history. */
function restore(key: string): GenerationState {
  const empty = { rows: [], notices: [] }
  if (!signedIn()) return empty
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(key) ?? '[]')
    if (!Array.isArray(saved)) return empty
    const rows = saved.filter((row): row is VideoProgress => row && typeof row.projectId === 'string'
      && typeof row.templateId === 'string' && typeof row.title === 'string' && chatOfProject(row.projectId)
      && ['Queued', 'Generating', 'Completed', 'Failed'].includes(row.status)
      && row.total === SCENE_NAMES.length && Number.isInteger(row.done) && row.done >= 0 && row.done <= row.total)
    return { rows, notices: [] }
  } catch {
    return empty
  }
}

/** Schedule the next poll only when the previous read has settled. */
function usePoll(enabled: boolean, read: () => Promise<void>): void {
  const poll = useEffectEvent(read)
  useEffect(() => {
    if (!enabled) return
    let live = true
    /** Stop scheduling when the last job finishes or the account changes. */
    async function refresh(): Promise<void> {
      await poll()
      if (live) timer = window.setTimeout(refresh, POLL_MS)
    }
    let timer = window.setTimeout(refresh, POLL_MS)
    return (): void => {
      live = false
      window.clearTimeout(timer)
    }
  }, [enabled])
}

/** Follow real clip jobs while the board changes sections or opens another project. */
export function VideoActivityProvider({ children, openElsewhere }: {
  children: ReactNode
  openElsewhere(projectId: string): void
}): ReactNode {
  const [key] = useState(() => accountKey('akva:video-watch'))
  const [state, setState] = useState(() => restore(key))
  const [focus, setFocus] = useState<VideoProgress | null>(null)
  const board = useRef<BoardVideo | null>(null)
  const { rows, notices } = state
  const report = useCallback((project: Project): void => {
    setState(previous => updateProgress(previous, project))
  }, [])
  const delayed = useCallback((projectId: string): void => {
    setState(previous => ({
      ...previous,
      rows: previous.rows.map(row => row.projectId === projectId && row.templateId && active(row)
        ? { ...row, delayed: true } : row),
    }))
  }, [])

  useEffect((): void => {
    if (!signedIn()) return
    try {
      localStorage.setItem(key, JSON.stringify(rows.filter(row => row.templateId)))
    } catch {
      // Private browsing may disable persistence. The current session still tracks its jobs.
    }
  }, [key, rows])

  /** Refresh each background project at most once per cycle, without overlapping reads. */
  const watching = rows.some(row => row.templateId && active(row))
  usePoll(watching, async (): Promise<void> => {
    const projects = new Set(rows.filter(row => row.templateId && active(row)).map(row => row.projectId))
    for (const id of projects) {
      if (id === board.current?.projectId) continue
      try {
        const project = await getApiClient().project(id)
        if (id !== board.current?.projectId) report(project)
      } catch (error) {
        if (error instanceof DomainError && ['NOT_FOUND', 'VALIDATION_ERROR'].includes(error.code)) {
          setState(previous => ({ ...previous, rows: previous.rows.filter(row => row.projectId !== id) }))
        } else delayed(id)
      }
    }
  })

  /** Keep concurrent templates separate and replace the preparing entry once its ID arrives. */
  function track(row: VideoProgress): void {
    setState(previous => ({
      ...previous,
      rows: [row, ...previous.rows.filter(other => active(other) && (row.projectId !== other.projectId
        || (other.templateId && other.templateId !== row.templateId)))],
    }))
  }

  /** Show preparation immediately, even when the user leaves the calling section during inference. */
  async function create(project: Project, source: TemplateSourceInput, title: string): Promise<VideoTemplate> {
    const preparing: VideoProgress = {
      projectId: project.id, templateId: null, post: source.campaignPost ?? undefined,
      status: 'Preparing', done: 0, total: 0, title,
    }
    track(preparing)
    try {
      const template = await getApiClient().createVideoTemplate(project.id, source)
      track(queued(project.id, template))
      return template
    } catch (error) {
      const failure: VideoProgress = { ...preparing, status: 'Failed', title: errorText(error) }
      setState(previous => ({
        rows: previous.rows.filter(row => row !== preparing),
        notices: [...previous.notices, failure],
      }))
      throw error
    } finally {
      if (board.current?.projectId === project.id) await board.current.reload()
    }
  }

  /** Open the target template even if this project's Video section already shows the editor. */
  function show(row: VideoProgress): void {
    if (board.current?.projectId === row.projectId) {
      board.current.open((): void => setFocus(row))
    } else {
      setFocus(row)
      openElsewhere(row.projectId)
    }
  }

  const dismiss = useCallback((): void => {
    setState(previous => ({ ...previous, notices: previous.notices.slice(1) }))
  }, [])
  const clearFocus = useCallback((): void => setFocus(null), [])
  const { shown, leaving } = useExit(notices[0] ?? null)
  const success = shown?.status === 'Completed'
  return <Activity value={{ rows, board, focus, clearFocus, report, delayed, create, track, show }}>
    {children}
    {shown && <Toast key={shown.templateId ?? shown.projectId} className="vp-toast" leaving={leaving} dismiss={dismiss}
      notice={{ tone: success ? 'ok' : 'err', text: success ? 'Video generation completed successfully.' : shown.templateId ? 'Video generation failed.' : shown.title }}
      action={shown.templateId ? { label: 'Open video', run: (): void => { show(shown); dismiss() } } : undefined} />}
  </Activity>
}

/** Reuse the board's project read for the active release and register its in-place navigation. */
export function useBoardVideo({ project, reload, error }: ProjectState, openSection: BoardVideo['open']): void {
  const { board, rows, report, delayed } = useVideoActivity()
  const open = useRef(openSection)
  open.current = openSection
  const id = project?.id
  useEffect(() => {
    if (!id) return
    board.current = { projectId: id, reload, open: (onArrival): void => open.current(onArrival) }
    return (): void => { board.current = null }
  }, [board, id, reload])
  const working = project?.videoJobs.some(pending) || rows.some(row => row.projectId === id && row.templateId && active(row))
  usePoll(!!working, reload)
  useEffect((): void => {
    if (!project) return
    if (error) delayed(project.id)
    else report(project)
  }, [project, error, report, delayed])
}
