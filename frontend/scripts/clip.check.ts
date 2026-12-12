// Isolated clip-edit regression cases.
import assert from 'node:assert/strict'
import { clipLength, clipProblem, clock, FORMATS, initialEdit, insert, locate, move, moveEdge, moveText, nearestFormat, offsetOf, placement, remove, segmentOf, split, stackRows, textEdge, textsAt, type ClipEdit } from '../src/videos/clip.ts'

const e = initialEdit('a', 20, 1080, 1920)
const seg = (edit: ClipEdit) => edit.segments.map((s) => `${s.source}:${s.start}-${s.end}`)

// Edges stay inside the source and MIN_SEGMENT apart.
assert.deepEqual(seg(moveEdge(e, 0, 'start', 5, 20)), ['a:5-20'])
assert.deepEqual(seg(moveEdge(e, 0, 'start', -3, 20)), ['a:0-20'])
assert.deepEqual(seg(moveEdge(e, 0, 'end', 50, 20)), ['a:0-20'])
assert.deepEqual(seg(moveEdge(e, 0, 'start', 19.9, 20)), ['a:19.8-20'])

// Split at clip time, insert another source, reorder, remove.
const two = split(e, 5)!
assert.deepEqual(seg(two), ['a:0-5', 'a:5-20'])
assert.equal(split(two, 5.1), null, 'too close to an edge')
assert.equal(split(two, 20), null, 'past the end')
const three = insert(two, 1, { ...segmentOf('b', 6), start: 2 })
assert.deepEqual(seg(three), ['a:0-5', 'b:2-6', 'a:5-20'])
assert.deepEqual(seg(split(three, 7)!), ['a:0-5', 'b:2-4', 'b:4-6', 'a:5-20'], 'split maps clip time to the inserted source')
assert.deepEqual(seg(move(three, 2, 0)), ['a:5-20', 'a:0-5', 'b:2-6'])
assert.deepEqual(seg(move(three, 0, 9)), ['b:2-6', 'a:5-20', 'a:0-5'], 'target clamps to the end')
assert.deepEqual(seg(remove(three, 1)!), ['a:0-5', 'a:5-20'])
assert.equal(remove(e, 0), null, 'last segment stays')

// Clip time maps across segments of different sources.
assert.equal(clipLength(three), 24)
assert.equal(offsetOf(three, 2), 9)
assert.deepEqual(locate(three, 0), { index: 0, time: 0 })
assert.deepEqual(locate(three, 6), { index: 1, time: 3 })
assert.deepEqual(locate(three, 9), { index: 2, time: 5 })
assert.deepEqual(locate(three, 99), { index: 2, time: 20 })

assert.equal(clipProblem(e), null)
assert.match(clipProblem(initialEdit('a', 0.5, 1080, 1920)) ?? '', /at least 1 s/)

// Format follows the first video's shape.
assert.deepEqual(e.format, FORMATS['9:16'])
assert.deepEqual(nearestFormat(1280, 720), FORMATS['16:9'])
assert.deepEqual(nearestFormat(1000, 990), FORMATS['1:1'])
assert.equal(split(e, 5)!.segments[1].fit, 'contain', 'split keeps the fit')

// Contain letterboxes, cover crops around the focus point.
assert.deepEqual(placement(1920, 1080, 1080, 1920, 'contain', 0.5, 0.5), { x: 0, y: 656.25, w: 1080, h: 607.5 })
const cover = placement(1920, 1080, 1080, 1920, 'cover', 0.5, 0.5)
assert.deepEqual([Math.round(cover.x), cover.y, Math.round(cover.w), cover.h], [-1167, 0, 3413, 1920])
assert.ok(Object.is(placement(1920, 1080, 1080, 1920, 'cover', 0, 0.5).x + 0, 0), 'focus 0 keeps the left edge')

// Texts: shown in their window, moved whole or by an edge.
const text = { id: 't', text: 'Hook', start: 1, end: 3, x: 0.5, y: 0.5, size: 0.06, color: '#ffffff', box: false }
const withText: ClipEdit = { ...e, texts: [text, { ...text, id: 'blank', text: '  ' }] }
assert.deepEqual(textsAt(withText, 0.5), [])
assert.deepEqual(textsAt(withText, 1).map((x) => x.id), ['t'], 'blank texts never show')
assert.deepEqual(textsAt(withText, 3), [])
assert.deepEqual([moveText(withText, 't', -2).texts[0].start, moveText(withText, 't', -2).texts[0].end], [0, 2])
assert.equal(textEdge(withText, 't', 'start', 2.9).texts[0].start, 2.7)
assert.equal(textEdge(withText, 't', 'end', 0).texts[0].end, 1.3)

assert.equal(clock(0), '0:00.0')
assert.equal(clock(65.25), '1:05.3')
assert.equal(clock(59.97), '1:00.0')
assert.equal(clock(-2.5), '−0:02.5')
// Overlapping texts stack on separate timeline rows.
assert.deepEqual(stackRows([{ start: 0, end: 2 }, { start: 2, end: 5 }, { start: 0, end: 3 }, { start: 3, end: 4 }]), [0, 0, 1, 1])
console.log('clip checks passed')
