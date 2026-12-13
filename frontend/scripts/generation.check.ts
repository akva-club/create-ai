import assert from 'node:assert/strict'
import type { VideoJob, VideoTemplate } from '../src/api/types.ts'
import { queued, updateProgress, type GenerationState } from '../src/videos/progress.ts'

const template: VideoTemplate = {
  id: 'target', createdAt: '', briefRevisionId: 'brief', generationMode: 'GENERATED', model: '', error: '',
  data: {
    name: 'Night drive', durationSeconds: 15, width: 1080, height: 1920, language: 'en',
    scenes: [[0, 3], [3, 11], [11, 15]].map(([startSecond, endSecond]) => ({ startSecond, endSecond, text: 'Night', direction: 'Pan' })),
    caption: '', reference: null, referenceSampleSize: 0, referenceScope: '', inspiration: null, assumptions: [],
    campaignPost: { runId: 'run', revision: 2, scriptId: 'S2', date: '2026-12-14', task: 'Show the road' },
  },
}
const newer = { ...template, id: 'newer' }
const project = { id: 'release', videoTemplates: [newer, template] }
const empty: GenerationState = { rows: [], notices: [] }

/** Return a single scene job from a newest-first project response. */
function job(scene: number, status: VideoJob['status'], templateId = template.id): VideoJob {
  return {
    id: `${templateId}-${scene}-${status}`, templateId, scene, kind: 'CLIP', status, createdAt: '',
    prompt: '', error: '', model: '', finishedAt: null, fileUrl: null, uploadId: null, filename: null,
    audioDuration: null, startSeconds: null, lyrics: [],
  }
}

const ready = [0, 1, 2].map(scene => job(scene, 'READY'))
const done = { ...project, videoJobs: ready }
assert.equal(updateProgress(empty, done), empty, 'Opening history must not announce old clips')
const waiting = updateProgress(empty, { ...project, videoJobs: [job(0, 'QUEUED'), job(1, 'QUEUED'), job(2, 'QUEUED')] })
assert.deepEqual(waiting.rows, [queued(project.id, template)])
const delayed = { ...waiting, rows: waiting.rows.map(row => ({ ...row, delayed: true })) }
assert.deepEqual(updateProgress(delayed, { ...project, videoJobs: [job(0, 'QUEUED')] }), waiting)
const partial = updateProgress(waiting, { ...project, videoJobs: [ready[0], job(1, 'RUNNING'), job(2, 'QUEUED')] })
assert.equal(partial.rows[0].done, 1)
assert.equal(partial.rows[0].status, 'Generating')
assert.equal(partial.rows[0].post?.scriptId, 'S2')
assert.equal(partial.notices.length, 0)
const completed = updateProgress(partial, done)
assert.equal(completed.rows[0].status, 'Completed')
assert.equal(completed.rows[0].done, 3)
assert.deepEqual(completed.notices, completed.rows)
assert.equal(updateProgress(completed, done), completed, 'Polling cannot repeat a toast')
const restored = { rows: completed.rows, notices: [] }
assert.equal(updateProgress(restored, done), restored, 'Reloading a completed batch stays quiet')

const retry = updateProgress(restored, { ...project, videoJobs: [job(1, 'RUNNING'), ...ready] })
assert.equal(retry.rows[0].done, 2, 'A previous clip cannot mark its replacement ready')
const failed = updateProgress(retry, { ...project, videoJobs: [job(1, 'FAILED'), ...ready] })
assert.equal(failed.rows[0].status, 'Failed')
assert.deepEqual(failed.notices.map(row => row.status), ['Failed'])
const concurrent = updateProgress(partial, { ...project, videoJobs: [job(0, 'RUNNING', newer.id), ...ready] })
assert.deepEqual(concurrent.rows.map(row => row.status), ['Generating', 'Completed'])
assert.deepEqual(concurrent.notices.map(row => row.templateId), [template.id])
const otherProject = { id: 'other', videoTemplates: [], videoJobs: [] }
assert.equal(updateProgress(concurrent, otherProject), concurrent)
console.log('generation: ok')
