import { interpolateZoom } from 'd3-interpolate'

// Board camera and card reveal. Animate only transform/opacity
// with samples and linear easing, so everything runs on the compositor.

// Card size on the board; CSS takes it from --cardW/--cardH (Board.tsx). CARD_H is the minimum height: the wide board stretches it (Geo.cardH) up to CARD_MAX_H.
export const CARD_W = 368
/** Below this width the compact board stacks the cards under the chat (responsive.css). */
export const SPLIT_WIDTH = 980
/** Card padding in card px: the title and the status line keep it from the card edge (.peek uses the same value). */
export const CARD_INSET = 30
export const CARD_H = 380
/** Tallest wide-board card: beyond it a card stops reading as a card, so a tall window leaves room around the pyramid. */
const CARD_MAX_H = 480

export interface Cam {
  x: number
  y: number
  s: number
}

export interface Geo {
  vw: number
  vh: number
  /** Left edge of the section in screen pixels, at the right edge of the chat on the wide board. */
  pageLeft: number
  /** Thumbnail factor for the section's own width and the full viewport height. */
  k: number
  miniW: number
  miniH: number
  /** Card height in board px: the wide board stretches the cards to fill the height beside the chat. */
  cardH: number
  centers: [number, number][]
  overview: Cam
  /** Release block size in board px; CSS takes it from --askW/--askH (Board.tsx). */
  ask: [number, number]
  /** Block scale on the board (--askQ): on the wide board it cancels the camera zoom-out so the chat keeps the brief's on-screen size. */
  askQ: number
  /** Sidebar width: the board fills the screen but fits with this margin on both sides, so the center stays at the window center. */
  side: number
  /** Left padding of the release block in block px (--chatPad, brief.css): CHAT_PAD on screen at any zoom, like the other sides (--chatZ). */
  pad: number
  /** Width the open panel covers now (side, or 0 while collapsed); the board chat grows left into the rest. */
  panel: number
}

// Central release block (.ask in board/styles/ask.css), centered at (0,0). Fixed width; height is the full screen during the brief,
// within [min, max] board px. Cards are placed from the block size.
// EDGE is the common margin: the block never comes closer to the window edge.
const EDGE = 32
// Top and bottom margin of the cards; the chat itself runs the full screen height.
const EDGE_Y = 12
function askSize(vw: number, vh: number, wide: boolean): [number, number] {
  const [w, min, max] = wide ? [920, 560, 1400] : [600, 760, 1400]
  const s = Math.min(1, (vw - 2 * EDGE) / w)
  return [w, Math.round(Math.min(max, Math.max(min, vh / s)))]
}

const PYRAMID_GAP = 80
/** Wide board: 5 card slots as a pyramid, 2 cards over 3, read left to right; its left edge at x0, centred on y = 0. */
function pyramid(x0: number, cardH: number): [number, number][] {
  const [dx, dy] = [CARD_W + PYRAMID_GAP, (cardH + PYRAMID_GAP) / 2]
  const x = x0 + CARD_W / 2
  return [[x + dx / 2, -dy], [x + 1.5 * dx, -dy], [x, dy], [x + dx, dy], [x + 2 * dx, dy]]
}

/** Narrow board: apex above the row of shoulders, shoulders above the block, legs below it. */
function column(askH: number): [number, number][] {
  const gap = 30
  const top = askH / 2 + gap + CARD_H / 2
  const x = CARD_W / 2 + 16
  return [[0, -top - CARD_H - gap], [x, -top], [x, top], [-x, top], [-x, -top]]
}

/** Narrow board-stage camera: fits the block and every card plus an 80 px margin, with 120 px above for the logo. */
function boardCam(ask: [number, number], centers: [number, number][], fw: number, vh: number): Cam {
  const W = 2 * Math.max(ask[0] / 2, ...centers.map(([x]) => Math.abs(x) + CARD_W / 2)) + 80
  const ys = centers.flatMap(([, y]) => [y - CARD_H / 2, y + CARD_H / 2]).concat(-ask[1] / 2, ask[1] / 2)
  const [y0, y1] = [Math.min(...ys) - 120, Math.max(...ys)]
  return { x: 0, y: (y0 + y1) / 2, s: Math.min(fw / W, vh / (y1 - y0 + 80), 1) }
}

// Wide board: the chat keeps the brief's on-screen zoom (text never shrinks) and narrows to BOARD_CHAT_W of its own px;
// the camera zooms out only as far as the pyramid needs to fit beside it. BOARD_GAP is in screen px.
const BOARD_CHAT_W = 520
const BOARD_GAP = 24
// Right margin of the wide board; on the left the chat sits flush against the panel (or the window edge while it is collapsed).
const BOARD_EDGE = 48
// Side padding of the release block (section.ask in briefs/brief.css), screen px; with the panel collapsed the board chat's
// padding clears the panel toggle (.side-toggle: left 8 + 34 px + 1 px borders, app/sidebar.css) with the same 8 px gap after it.
const CHAT_PAD = 32
// Width of the bare start field (.ask.intake in ask.css).
const INTAKE_W = 560
const TOGGLE_CLEAR = 52
// Default panel width (Sidebar.tsx): the chat zoom is fitted to it, whatever width the panel is dragged to.
const ZOOM_SIDE = 220

/**
 * Wide board stage fitted into the area right of the open panel (side px); sb is the brief's zoom, kept by the chat.
 * Cards keep the zoom they have beside the open panel; while it is collapsed (panel < side) the chat widens left by the difference.
 */
function wideBoard(askH: number, sb: number, vw: number, vh: number, side: number, panel: number, cardH: number): Pick<Geo, 'centers' | 'overview' | 'ask' | 'askQ' | 'pad' | 'pageLeft'> {
  const extra = side - panel
  const chatW = BOARD_CHAT_W * sb + extra
  const [cardsW, cardsH] = [3 * CARD_W + 2 * PYRAMID_GAP, 2 * cardH + PYRAMID_GAP]
  const s = Math.min(1, (vw - side - BOARD_EDGE - BOARD_CHAT_W * sb - BOARD_GAP) / cardsW, (vh - 2 * EDGE_Y) / cardsH)
  const half = chatW / s / 2
  const x0 = half + BOARD_GAP / s
  return {
    pageLeft: vw >= SPLIT_WIDTH ? panel + chatW : 0,
    centers: pyramid(x0, cardH),
    overview: { x: -half - (panel - vw / 2) / s, y: 0, s },
    ask: [BOARD_CHAT_W + extra / sb, askH],
    askQ: sb / s,
    // At the bare window edge the content clears the panel toggle; eased in while the panel slides.
    pad: (CHAT_PAD + (TOGGLE_CLEAR - CHAT_PAD) * (side > 0 ? 1 - panel / side : 1)) / sb,
  }
}

/** On-screen box of the block (centred at board 0,0, scale-origin centre) for geo g: [left, top, width, height, zoom]. */
function askBox(g: Geo): [number, number, number, number, number] {
  const q = g.askQ * g.overview.s
  const [w, h] = [g.ask[0] * q, g.ask[1] * q]
  return [g.vw / 2 - g.overview.x * g.overview.s - w / 2, g.vh / 2 - g.overview.y * g.overview.s - h / 2, w, h, q]
}

/**
 * Block style at eased progress e of a camera flight from geo a to geo b, under camera c: its on-screen box and zoom move
 * straight from a's to b's, independent of the camera's curved path, so an edge both geos share (the left one) stays put.
 * It counters the camera exactly only when applied in the same frame as c (Board.tsx drives both from one loop).
 */
export function askFrame(a: Geo, b: Geo, c: Cam, e: number): Record<'width' | 'height' | 'left' | 'top' | 'transform', string> {
  const [A, B] = [askBox(a), askBox(b)]
  const [x, y, sw, sh, q] = A.map((v, i) => v + (B[i] - v) * e)
  const [w, h] = [sw / q, sh / q]
  // Offset in board px from (0,0) to the box centre under camera c.
  const [dx, dy] = [(x + sw / 2 - a.vw / 2) / c.s + c.x, (y + sh / 2 - a.vh / 2) / c.s + c.y]
  return { width: `${w}px`, height: `${h}px`, left: `${-w / 2}px`, top: `${-h / 2}px`, transform: `translate(${dx}px,${dy}px) scale(${q / c.s})` }
}

/** Wide board card height: the pyramid, scaled to fit the width beside the chat, fills the window height, between CARD_H and CARD_MAX_H. */
function wideCardH(sb: number, vw: number, vh: number, side: number): number {
  const s = Math.min(1, (vw - side - BOARD_EDGE - BOARD_CHAT_W * sb - BOARD_GAP) / (3 * CARD_W + 2 * PYRAMID_GAP))
  return Math.min(CARD_MAX_H, Math.max(CARD_H, ((vh - 2 * EDGE_Y) / s - PYRAMID_GAP) / 2))
}

/** Board stage: track field only → release and brief chat → cards after the brief. */
export type Stage = 'intake' | 'brief' | 'board'

export function geometry(vw: number, vh: number, stage: Stage, side = 0, panel = side): Geo {
  const wide = vw >= 760
  const fw = vw - 2 * side
  // Wide window: the chat zoom (and the block height it derives from) uses the default panel width, so dragging the panel does not rescale the chat.
  const zw = wide && side > 0 ? vw - 2 * ZOOM_SIDE : fw
  const ask = askSize(zw, vh, wide)
  const bs = Math.min(1, (zw - 2 * EDGE) / ask[0], vh / ask[1])
  // Wide window: the brief chat fills the width right of the panel (the whole window while it is collapsed), centred in it;
  // its zoom does not depend on the panel.
  // The messages get their side room from the block's own padding (brief.css).
  const brief = { x: wide ? -panel / 2 / bs : 0, y: 0, s: bs }
  const briefAsk: [number, number] = wide ? [(vw - panel) / bs, ask[1]] : ask
  const cardH = wide ? wideCardH(brief.s, vw, vh, side) : CARD_H
  const board = stage === 'board' && wide ? wideBoard(ask[1], brief.s, vw, vh, side, panel, cardH) : null
  const pageLeft = board?.pageLeft ?? 0
  const pageWidth = vw - pageLeft
  const k = Math.max(CARD_W / pageWidth, cardH / vh)
  const base = { vw, vh, pageLeft, k, miniW: pageWidth * k, miniH: vh * k, cardH, side, panel }
  if (board) return { ...base, ...board }
  const centers = wide ? pyramid(ask[0] / 2 + PYRAMID_GAP, cardH) : column(ask[1])
  // Before the track only the .ask.intake field (INTAKE_W) is visible, until the brief ends only the release block; scale is computed from what is visible.
  const overview =
    stage === 'board'
      ? boardCam(ask, centers, fw, vh)
      : stage === 'brief'
        ? brief
        : { x: 0, y: 0, s: Math.min(1, (zw - 2 * EDGE) / Math.min(ask[0], INTAKE_W)) }
  return { ...base, centers, overview, ask: stage === 'brief' ? briefAsk : ask, askQ: 1, pad: stage === 'brief' ? CHAT_PAD / bs : CHAT_PAD }
}

export const ease3 = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2)
export const EASE_UI = 'cubic-bezier(.65,0,.35,1)'
/** Moving between the empty start field and an open chat, both ways: slow enough to follow, with a long soft landing. */
export const CHAT_MOVE: KeyframeAnimationOptions = { duration: 650, easing: 'cubic-bezier(.4,0,.2,1)' }

export const camTransform = (g: Geo, c: Cam) => `translate(${g.vw / 2}px,${g.vh / 2}px) scale(${c.s}) translate(${-c.x}px,${-c.y}px)`
const P = 0.45 // far layer parallax
export const farTransform = (g: Geo, c: Cam) =>
  `translate(${g.vw / 2}px,${g.vh / 2}px) scale(${c.s ** P}) translate(${-c.x * P}px,${-c.y * P}px)`

/** Move only the cards relative to the board's overview so the chat stays still during a flight. */
export function deckTransform(g: Geo, c: Cam): string {
  const { x, y, s } = g.overview
  return `translate(${x}px,${y}px) scale(${c.s / s}) translate(${-c.x}px,${-c.y}px)`
}

/** Place the thumbnail's top left at the section origin with the page at 1:1 scale. */
export function fitCam(g: Geo, i: number): Cam {
  const [cx, cy] = g.centers[i]
  return { x: cx - CARD_W / 2 + (g.vw / 2 - g.pageLeft) * g.k, y: cy - g.cardH / 2 + g.miniH / 2, s: 1 / g.k }
}

/** van Wijk–Nuij trajectory: camera at eased progress e (0…1). */
export function camPath(g: Geo, a: Cam, b: Cam): (e: number) => Cam {
  const zi = interpolateZoom([a.x, a.y, g.vw / a.s], [b.x, b.y, g.vw / b.s])
  return (e) => {
    const [x, y, w] = zi(e)
    return { x, y, s: g.vw / w }
  }
}

/** Interpolate around the section centre so the zoom never arcs across the chat. Return viewport cameras. */
export function flight(g: Geo, a: Cam, b: Cam): { cams: Cam[]; D: number } {
  const width = g.vw - g.pageLeft
  const shift = g.pageLeft / 2
  const zi = interpolateZoom([a.x + shift / a.s, a.y, width / a.s], [b.x + shift / b.s, b.y, width / b.s])
  const cams = Array.from({ length: 61 }, (_, n: number): Cam => {
    const [x, y, w] = zi(ease3(n / 60))
    const s = width / w
    return { x: x - shift / s, y, s }
  })
  return { cams, D: Math.min(1350, Math.max(800, zi.duration * 0.56)) }
}

/** Reveal o ∈ [0,1]: the clip is shrunk, the page stretched back, so the crop shows without distortion. */
export function reveal(g: Geo, o: number) {
  const sx = (CARD_W + (g.miniW - CARD_W) * o) / g.miniW
  const sy = (g.cardH + (g.miniH - g.cardH) * o) / g.miniH
  const r = 12 * Math.max(0, 1 - o / 0.25)
  return { sx, sy, r, clip: `scale(${sx},${sy})`, pg: `scale(${g.k / sx},${g.k / sy})`, radius: `${r / sx}px / ${r / sy}px` }
}

export interface Pose {
  dx: number
  dy: number
  s: number
}

export interface Poses {
  ext: number
  h1: Pose
  tl: Pose
  pm: Pose
}

export const poseAt = (p: Pose, o: number) => `translate(${p.dx * (1 - o)}px,${p.dy * (1 - o)}px) scale(${1 + (p.s - 1) * (1 - o)})`

/** Layout offset of an element relative to root: offsetLeft/Top ignore transform, unlike getBoundingClientRect. */
function offsetIn(el: HTMLElement, root: HTMLElement) {
  let x = 0
  let y = 0
  let cur: HTMLElement | null = el
  while (cur && cur !== root) {
    x += cur.offsetLeft
    y += cur.offsetTop
    cur = cur.offsetParent as HTMLElement | null
  }
  return { x, y }
}

/** Poses of page parts in the card (in page px). sec is the section page root (position: relative). */
/** Card poses of one section page. h1Scale: a shared title scale, so every card's title has the same size. */
export function measure(sec: HTMLElement, g: Geo, h1Scale?: number): Poses {
  const cw = CARD_W / g.k
  const ch = g.cardH / g.k
  const Hn = sec.querySelector<HTMLElement>('.hero-body')!.offsetHeight
  // The header fills the whole card: the card shows only the title and the status line.
  const ext = Math.max(0, ch - Hn)
  const H = Hn + ext

  const h1 = sec.querySelector<HTMLElement>('.sec-h1')!
  const a = offsetIn(h1, sec)
  const inset = CARD_INSET / g.k
  const s1 = h1Scale ?? Math.min(2.3, (cw - 2 * inset) / h1.offsetWidth, (0.4 * Hn) / h1.offsetHeight)
  const h1Pose = { dx: inset - a.x, dy: inset - a.y, s: s1 }

  const tl = sec.querySelector<HTMLElement>('.tiles')!
  const b = offsetIn(tl, sec)
  const last = tl.lastElementChild as HTMLElement | null
  const wt = last ? last.offsetLeft + last.offsetWidth : tl.offsetWidth
  const ht = tl.offsetHeight
  // shortcut: on a narrow screen the header does not fit in the card (ch−H ≤ 0), so the tiles are just small.
  const s2 = Math.max(0.3, Math.min(2.6, (0.86 * cw) / wt, (0.6 * (ch - H)) / ht))
  const tlPose = { dx: cw / 2 - (wt * s2) / 2 - b.x, dy: (H + ch) / 2 - (ht * s2) / 2 - b.y, s: s2 }

  return { ext, h1: h1Pose, tl: tlPose, pm: { dx: 0, dy: ext, s: 1 } }
}

/** Card elements animated during the reveal. */
export interface CardEls {
  root: HTMLElement
  /** Light edge over the cover; fades during the flight. The stack and contact shadow are not animated:
   *  Chrome rasterizes an animated element in .board at ×1/k·DPR, and blur shadows there cost 50–100 ms of GPU per frame
   *  (dropped frames and tile flicker). Kept static, they stay in the board layer and move off screen on their own. */
  shadow: HTMLElement[]
  clip: HTMLElement
  pg: HTMLElement
  h1: HTMLElement
  tl: HTMLElement
  pm: HTMLElement
  hide: HTMLElement[]
  /** Card-only status line: fades out at the start of the flight in. */
  peek: HTMLElement | null
}

// Share of the reveal over which the status line dissolves at the start of the flight in.
const PEEK_OUT = 0.1

export function cardEls(root: HTMLElement): CardEls {
  const q = (s: string) => root.querySelector<HTMLElement>(s)!
  return {
    root,
    shadow: [...root.querySelectorAll<HTMLElement>('.bedge')],
    clip: q('.clip'),
    pg: q('.pg'),
    h1: q('.sec-h1'),
    tl: q('.tiles'),
    pm: q('.page-main'),
    hide: [...root.querySelectorAll<HTMLElement>('.mini-hide')],
    peek: root.querySelector<HTMLElement>('.peek'),
  }
}

/** WAAPI reveal from o=from to o=to: 41 samples, linear, fill both. border-radius only on frames where it changes. */
export function animateReveal(c: CardEls, g: Geo, p: Poses, from: number, to: number, duration: number, delay = 0): Animation[] {
  const N = 40
  const os = Array.from({ length: N + 1 }, (_, n) => from + (to - from) * ease3(n / N))
  const opts: KeyframeAnimationOptions = { duration, delay, easing: 'linear', fill: 'both' }
  const rv = os.map((o) => reveal(g, o))
  const radius = rv
    .map((r, n) => ({ offset: n / N, borderRadius: r.radius, r: r.r }))
    .filter((f, n, all) => n === 0 || n === N || f.r !== all[n - 1].r || f.r !== all[n + 1].r)
    .map(({ offset, borderRadius }) => ({ offset, borderRadius }))
  return [
    c.clip.animate(rv.map((r) => ({ transform: r.clip })), opts),
    c.pg.animate(rv.map((r) => ({ transform: r.pg })), opts),
    c.clip.animate(radius, opts),
    c.h1.animate(os.map((o) => ({ transform: poseAt(p.h1, o) })), opts),
    c.tl.animate(os.map((o) => ({ transform: poseAt(p.tl, o) })), opts),
    c.pm.animate(os.map((o) => ({ transform: poseAt(p.pm, o) })), opts),
    ...c.hide.map((el) => el.animate(os.map((o) => ({ opacity: Math.max(0, 2 * (o - 0.5)) })), opts)),
    ...(c.peek ? [c.peek.animate(os.map((o) => ({ opacity: Math.max(0, 1 - o / PEEK_OUT) })), opts)] : []),
  ]
}

// The two sleeves stacked behind a card (.bshadow ::before / ::after, card.css) and where they scatter to when it opens.
const SLEEVES = [
  { pseudoElement: '::before', off: 'translate(45px,-20px) rotate(12deg) scale(0.96)' },
  { pseudoElement: '::after', off: 'translate(-30px,-12px) rotate(-8deg) scale(0.98)' },
]

/** The sleeves' current transform and opacity; read it before body.flying drops their hover fan. */
export function sleevePoses(card: HTMLElement): Keyframe[] {
  const sleeve = card.querySelector('.bshadow')
  if (!sleeve) return []
  return SLEEVES.map(({ pseudoElement }) => {
    const cs = getComputedStyle(sleeve, pseudoElement)
    return { transform: cs.transform, opacity: cs.opacity }
  })
}

/** Over a flight of `duration`: opening (out), the sleeves scatter lightly from `from` and dissolve; closing, they
 *  gather back into `from`. Only transform and opacity; the animations hold their end state until cancelled. */
export function dealSleeves(card: HTMLElement, from: Keyframe[], duration: number, out: boolean): Animation[] {
  const sleeve = card.querySelector('.bshadow')
  if (!sleeve) return []
  return SLEEVES.map(({ pseudoElement, off }, n) => {
    const away: Keyframe = { transform: off, opacity: 0 }
    const frames = out ? [from[n], away] : [away, from[n]]
    return sleeve.animate(frames, { pseudoElement, duration, easing: EASE_UI, fill: 'forwards' })
  })
}

/** Pin the reveal inline (o=1) or remove inline styles (null → state o=0 from CSS variables). */
export function setOpenInline(c: CardEls, g: Geo | null) {
  const r = g && reveal(g, 1)
  c.clip.style.transform = r ? r.clip : ''
  c.clip.style.borderRadius = r ? '0' : ''
  c.pg.style.transform = r ? r.pg : ''
  for (const el of [c.h1, c.tl, c.pm]) el.style.transform = r ? 'none' : ''
  for (const el of c.hide) el.style.opacity = r ? '1' : ''
  if (c.peek) c.peek.style.opacity = r ? '0' : ''
  for (const el of c.shadow) el.style.opacity = r ? '0' : ''
}

/** Point on the cubic Bézier line from the center to the card; the card flies out along it on enter. */
export function linkPath(cx: number, cy: number) {
  return `M0 0 C ${cx / 2} 0 ${cx / 2} ${cy} ${cx} ${cy}`
}
export function linkPoint(cx: number, cy: number, t: number): [number, number] {
  const u = 1 - t
  // P0=(0,0), P1=(cx/2,0), P2=(cx/2,cy), P3=(cx,cy)
  const x = 3 * u * u * t * (cx / 2) + 3 * u * t * t * (cx / 2) + t ** 3 * cx
  const y = 3 * u * t * t * cy + t ** 3 * cy
  return [x, y]
}

export const finished = (anims: Animation[]) => Promise.all(anims.map((a) => a.finished.catch(() => {})))
