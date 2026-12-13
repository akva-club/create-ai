import type { CampaignPostSourceInput, Project, VideoJob, VideoTemplate } from '../api/types'

type VideoProject = Pick<Project, 'id' | 'videoJobs' | 'videoTemplates'>

export const SCENE_NAMES = ['Hook', 'Story', 'Question'] as const

export type GenerationStatus = 'Preparing' | 'Queued' | 'Generating' | 'Completed' | 'Failed'

export interface VideoProgress {
  projectId: string
  templateId: string | null
  post?: CampaignPostSourceInput
  title: string
  status: GenerationStatus
  delayed?: boolean
  done: number
  total: number
}

/** A queued or running job still needs updates from the worker. */
export function pending(job: VideoJob): boolean {
  return job.status === 'QUEUED' || job.status === 'RUNNING'
}

/** A template request and its queued scenes both count as active work. */
export function active(row: VideoProgress): boolean {
  return row.status !== 'Completed' && row.status !== 'Failed'
}

/** Project jobs are newest first. A retry supersedes any previous success for its scene. */
export function sceneClips(project: VideoProject, template: VideoTemplate): (VideoJob | null)[] {
  return template.data.scenes.map((_, scene) => project.videoJobs.find(
    job => job.kind === 'CLIP' && job.templateId === template.id && job.scene === scene,
  ) ?? null)
}

/** Track a submitted batch immediately, before the next project read. */
export function queued(projectId: string, template: VideoTemplate): VideoProgress {
  const { campaignPost, name, scenes } = template.data
  return {
    projectId, templateId: template.id, post: campaignPost, title: name,
    status: 'Queued', done: 0, total: scenes.length,
  }
}

/** Measure actual scene results independently of audio jobs, other templates and previous renders. */
export function clipProgress(project: VideoProject, template: VideoTemplate): VideoProgress | null {
  const clips = sceneClips(project, template)
  const done = clips.filter(job => job?.status === 'READY').length
  let status: GenerationStatus
  if (clips.some(job => job && pending(job))) {
    status = done || clips.some(job => job?.status === 'RUNNING') ? 'Generating' : 'Queued'
  } else if (clips.some(job => job?.status === 'FAILED')) {
    status = 'Failed'
  } else if (clips.length && done === clips.length) {
    status = 'Completed'
  } else {
    return null
  }
  return { ...queued(project.id, template), status, done }
}

export interface GenerationState {
  rows: VideoProgress[]
  notices: VideoProgress[]
}

/** Follow every active batch and announce each transition to a terminal state once. */
export function updateProgress(state: GenerationState, project: VideoProject): GenerationState {
  const { rows, notices } = state
  const finished: VideoProgress[] = []
  const next = [...rows]
  const pendingTemplates = new Set(project.videoJobs.filter(job => job.kind === 'CLIP' && pending(job)).map(job => job.templateId))
  for (const template of project.videoTemplates) {
    const index = next.findIndex(row => row.templateId === template.id)
    if (index < 0 && !pendingTemplates.has(template.id)) continue
    const row = clipProgress(project, template)
    if (index < 0) {
      if (row && active(row)) next.push(row)
    } else if (!row) {
      next.splice(index, 1)
    } else if (next[index].delayed || next[index].status !== row.status || next[index].done !== row.done) {
      if (active(next[index]) && !active(row)) finished.push(row)
      next[index] = row
    }
  }
  const visible = next.filter(active)
  const last = finished[0] ?? next.find(row => !active(row))
  if (last) visible.push(last)
  if (visible.length === rows.length && visible.every((row, i) => row === rows[i])) return state
  return { rows: visible, notices: finished.length ? [...notices, ...finished] : notices }
}
