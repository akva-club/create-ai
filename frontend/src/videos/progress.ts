import { useEffect, useRef, useSyncExternalStore } from 'react'
import { getApiClient } from '../api/client'
import type { Project, VideoJob } from '../api/types'

/** Clip generation of one project, shown above the credits while the user moves around the site. */
export interface VideoProgress {
  projectId: string
  done: number
  total: number
  finished: boolean
}

const POLL_MS = 5000
// The watched project survives page reloads, so a reopened site keeps showing the progress.
const WATCH_KEY = 'akva:video-watch'
let watched: string | null = localStorage.getItem(WATCH_KEY)
let current: VideoProgress | null = null
// The project the board shows refreshes itself; others are read here.
let boardProject: string | null = null
let openHere: (() => void) | null = null
let openElsewhere: ((projectId: string) => void) | null = null
const listeners = new Set<() => void>()

function publish(next: VideoProgress | null): void {
  current = next
  listeners.forEach((listener) => listener())
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

function stopWatching(): void {
  watched = null
  localStorage.removeItem(WATCH_KEY)
}

const pending = (job: VideoJob): boolean => job.status === 'QUEUED' || job.status === 'RUNNING'

/** The newest clip job of each scene of the newest template. */
function latestClips(project: Project): VideoJob[] {
  const template = project.videoTemplates[0]
  if (!template) return []
  return template.data.scenes
    .map((_, scene) => project.videoJobs.find((j) => j.kind === 'CLIP' && j.templateId === template.id && j.scene === scene))
    .filter((job): job is VideoJob => job != null)
}

/** Open the video section of a project: in place when the board shows it, else by switching releases. */
export function openVideo(projectId: string): void {
  if (boardProject === projectId && openHere) openHere()
  else openElsewhere?.(projectId)
}

/** Follow the clips of a project from now on, wherever the user goes. */
export function watchClips(projectId: string): void {
  watched = projectId
  localStorage.setItem(WATCH_KEY, projectId)
}

/**
 * Update the progress from fresh project data. A finished batch keeps its check until an MP4 is made from it;
 * a batch with a failed clip disappears (the error shows next to the scene).
 */
export function reportProject(project: Project): void {
  if (project.id !== watched) return
  const clips = latestClips(project)
  const template = project.videoTemplates[0]
  const total = template?.data.scenes.length ?? 0
  const done = clips.filter((j) => j.status === 'READY').length
  if (clips.some(pending)) {
    publish({ projectId: project.id, done, total, finished: false })
    return
  }
  const lastClip = clips.reduce((at, j) => (j.finishedAt && j.finishedAt > at ? j.finishedAt : at), '')
  const rendered = project.videoRenders.some((r) => r.templateId === template?.id && r.createdAt > lastClip)
  if (total > 0 && done === total && !rendered) {
    publish({ projectId: project.id, done, total, finished: true })
    return
  }
  stopWatching()
  publish(null)
}

/** The progress to show, null when no clips are being made or were just made. */
export function useVideoProgress(): VideoProgress | null {
  return useSyncExternalStore(subscribe, () => current)
}

/** How the app opens another release's video section; registered once by the app shell. */
export function useOpenElsewhere(open: (projectId: string) => void): void {
  const latest = useRef(open)
  latest.current = open
  useEffect(() => {
    openElsewhere = (projectId) => latest.current(projectId)
    return () => void (openElsewhere = null)
  }, [])
}

/** Read the watched project every few seconds unless the board already keeps it fresh. */
export function useClipWatcher(): void {
  useEffect(() => {
    // After a reload, learn at once whether the watched batch is running or finished.
    if (watched && watched !== boardProject) void getApiClient().project(watched).then(reportProject, () => undefined)
    const timer = window.setInterval(() => {
      const id = watched
      // A finished batch only changes when an MP4 is made, which happens on the board.
      if (!id || id === boardProject || (current?.finished && current.projectId === id)) return
      getApiClient()
        .project(id)
        .then(reportProject, () => {
          stopWatching()
          publish(null)
        })
    }, POLL_MS)
    return () => window.clearInterval(timer)
  }, [])
}

/**
 * For the project open on the board: refresh it while the video PC has work, report its clips, and let the ring
 * open its video section in place. Clips already running when it opens are followed too.
 */
export function useBoardVideo(project: Project | null, reload: () => Promise<void>, openSection: () => void): void {
  const open = useRef(openSection)
  open.current = openSection
  const id = project?.id ?? null
  useEffect(() => {
    boardProject = id
    openHere = () => open.current()
    return () => {
      boardProject = null
      openHere = null
    }
  }, [id])
  const working = !!project?.videoJobs.some(pending)
  useEffect(() => {
    if (!working) return
    const timer = window.setInterval(() => void reload(), POLL_MS)
    return () => window.clearInterval(timer)
  }, [working, reload])
  useEffect(() => {
    if (!project) return
    if (!watched && latestClips(project).some(pending)) watchClips(project.id)
    reportProject(project)
  }, [project])
}
