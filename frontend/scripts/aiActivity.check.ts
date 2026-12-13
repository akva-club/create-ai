import assert from 'node:assert/strict'
import { AiActivity } from '../src/api/AiActivity.ts'

const activity = new AiActivity()
const updates: boolean[] = []
const unsubscribe = activity.subscribe(() => updates.push(activity.active()))
const slow = Promise.withResolvers<string>()
const fast = Promise.withResolvers<number>()
const first = activity.track(slow.promise)
const second = activity.track(fast.promise)
assert.equal(activity.active(), true)
fast.resolve(42)
assert.equal(await second, 42)
assert.equal(activity.active(), true)
slow.reject(new DOMException('Stopped', 'AbortError'))
await assert.rejects(first, { name: 'AbortError' })
assert.equal(activity.active(), false)
assert.deepEqual(updates, [true, false])

const error = new Error('Request failed')
await assert.rejects(activity.track(Promise.reject(error)), error)
assert.equal(activity.active(), false)
unsubscribe()
await activity.track(Promise.resolve())
assert.deepEqual(updates, [true, false, true, false])
console.log('AI progress checks passed.')
