import assert from 'node:assert/strict'
import { CARD_W, fitCam, flight, geometry } from '../src/board/engine.ts'

/** Allow floating point rounding in the projection from board to screen pixels. */
function near(actual: number, expected: number): void {
  assert.ok(Math.abs(actual - expected) < 1e-6, `Expected ${expected}px, got ${actual}px`)
}

for (const [width, height, side, panel] of [
  [1920, 860, 220, 220],
  [1920, 860, 220, 0],
  [1440, 900, 360, 165],
  [1100, 720, 360, 360],
  [980, 720, 0, 0],
]) {
  const g = geometry(width, height, 'board', side, panel)
  const { x, s } = g.overview
  const chatRight = width / 2 + (g.ask[0] * g.askQ / 2 - x) * s
  near(g.pageLeft, chatRight)
  near(g.miniW / g.k, width - chatRight)
  near(g.miniH / g.k, height)
  for (const [index, [cx, cy]] of g.centers.entries()) {
    const camera = fitCam(g, index)
    near(width / 2 + (cx - CARD_W / 2 - camera.x) * camera.s, chatRight)
    near(height / 2 + (cy - g.cardH / 2 - camera.y) * camera.s, 0)
    near(camera.s * g.k, 1)
    for (const frame of flight(g, camera, g.overview).cams) {
      const left = width / 2 + (cx - CARD_W / 2 - frame.x) * frame.s
      assert.ok(left >= chatRight - 1e-6, 'The returning section must stay clear of the chat.')
    }
  }
}

for (const width of [390, 979]) {
  const g = geometry(width, 844, 'board')
  assert.equal(g.pageLeft, 0)
  near(g.miniW / g.k, width)
}

console.log('board: ok')
