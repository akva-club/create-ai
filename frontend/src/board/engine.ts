import { interpolateZoom } from 'd3-interpolate'





export const CARD_W = 368
export const CARD_H = 230

export interface Cam {
  x: number
  y: number
  s: number
}

export interface Geo {
  vw: number
  vh: number

  k: number
  miniW: number
  miniH: number
  centers: [number, number][]
  overview: Cam

  ask: [number, number]

  side: number
}



const EDGE = 32
function askSize(vw: number, vh: number, wide: boolean): [number, number] {
  const [w, min, max] = wide ? [920, 560, 1400] : [600, 760, 1400]
  const s = Math.min(1, (vw - 2 * EDGE) / w)
  return [w, Math.round(Math.min(max, Math.max(min, (vh - 2 * EDGE) / s)))]
}


function star([askW, askH]: [number, number], wide: boolean): [number, number][] {
  const gap = wide ? 40 : 30
  const top = askH / 2 + gap + CARD_H / 2
  if (wide) {

    const side = askW / 2 + gap + CARD_W / 2
    return [[0, -top], [side, -0.31 * top], [0.62 * side, top], [-0.62 * side, top], [-side, -0.31 * top]]
  }

  const x = CARD_W / 2 + 16
  return [[0, -top - CARD_H - gap], [x, -top], [x, top], [-x, top], [-x, -top]]
}


export type Stage = 'intake' | 'brief' | 'board'

export function geometry(vw: number, vh: number, stage: Stage, side = 0): Geo {
  const wide = vw >= 760
  const k = Math.max(CARD_W / vw, CARD_H / vh)
  const fw = vw - 2 * side
  const ask = askSize(fw, vh, wide)
  const centers = star(ask, wide)

  const ys = centers.flatMap(([, y]) => [y - CARD_H / 2, y + CARD_H / 2]).concat(-ask[1] / 2, ask[1] / 2)
  const W = 2 * Math.max(ask[0] / 2, ...centers.map(([x]) => Math.abs(x) + CARD_W / 2)) + 80
  const [y0, y1] = [Math.min(...ys) - (wide ? 0 : 120), Math.max(...ys)]

  const overview =
    stage === 'board'
      ? { x: 0, y: (y0 + y1) / 2, s: Math.min(fw / W, vh / (y1 - y0 + 80), 1) }
      : stage === 'brief'
        ? { x: 0, y: 0, s: Math.min(1, (fw - 2 * EDGE) / ask[0], (vh - 2 * EDGE) / ask[1]) }
        : { x: 0, y: 0, s: Math.min(1, (fw - 2 * EDGE) / Math.min(ask[0], 640)) }
  return { vw, vh, k, miniW: vw * k, miniH: vh * k, centers, overview, ask, side }
}

export const ease3 = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2)
export const EASE_UI = 'cubic-bezier(.65,0,.35,1)'

export const camTransform = (g: Geo, c: Cam) => `translate(${g.vw / 2}px,${g.vh / 2}px) scale(${c.s}) translate(${-c.x}px,${-c.y}px)`
const P = 0.45
export const farTransform = (g: Geo, c: Cam) =>
  `translate(${g.vw / 2}px,${g.vh / 2}px) scale(${c.s ** P}) translate(${-c.x * P}px,${-c.y * P}px)`


export function fitCam(g: Geo, i: number): Cam {
  const [cx, cy] = g.centers[i]
  return { x: cx - CARD_W / 2 + g.miniW / 2, y: cy - CARD_H / 2 + g.miniH / 2, s: 1 / g.k }
}


export function flight(g: Geo, a: Cam, b: Cam) {
  const zi = interpolateZoom([a.x, a.y, g.vw / a.s], [b.x, b.y, g.vw / b.s])
  const cams = Array.from({ length: 61 }, (_, n) => {
    const [x, y, w] = zi(ease3(n / 60))
    return { x, y, s: g.vw / w }
  })
  return { cams, D: Math.min(1700, Math.max(1000, zi.duration * 0.7)) }
}


export function reveal(g: Geo, o: number) {
  const sx = (CARD_W + (g.miniW - CARD_W) * o) / g.miniW
  const sy = (CARD_H + (g.miniH - CARD_H) * o) / g.miniH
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


export function measure(sec: HTMLElement, g: Geo): Poses {
  const cw = CARD_W / g.k
  const ch = CARD_H / g.k
  const Hn = sec.querySelector<HTMLElement>('.hero-body')!.offsetHeight
  const ext = Math.max(0, 0.74 * ch - Hn)
  const H = Hn + ext

  const h1 = sec.querySelector<HTMLElement>('.sec-h1')!
  const a = offsetIn(h1, sec)
  const s1 = Math.min(2.3, (0.6 * cw) / h1.offsetWidth, (0.4 * Hn) / h1.offsetHeight)
  const h1Pose = { dx: cw / 2 - (h1.offsetWidth * s1) / 2 - a.x, dy: 0.54 * Hn - (h1.offsetHeight * s1) / 2 - a.y, s: s1 }

  const tl = sec.querySelector<HTMLElement>('.tiles')!
  const b = offsetIn(tl, sec)
  const last = tl.lastElementChild as HTMLElement | null
  const wt = last ? last.offsetLeft + last.offsetWidth : tl.offsetWidth
  const ht = tl.offsetHeight

  const s2 = Math.max(0.3, Math.min(2.6, (0.86 * cw) / wt, (0.6 * (ch - H)) / ht))
  const tlPose = { dx: cw / 2 - (wt * s2) / 2 - b.x, dy: (H + ch) / 2 - (ht * s2) / 2 - b.y, s: s2 }

  return { ext, h1: h1Pose, tl: tlPose, pm: { dx: 0, dy: ext, s: 1 } }
}


export interface CardEls {
  root: HTMLElement

  shadow: HTMLElement[]
  clip: HTMLElement
  pg: HTMLElement
  h1: HTMLElement
  tl: HTMLElement
  pm: HTMLElement
  hide: HTMLElement[]
}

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
  }
}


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
  ]
}


export function setOpenInline(c: CardEls, g: Geo | null) {
  const r = g && reveal(g, 1)
  c.clip.style.transform = r ? r.clip : ''
  c.clip.style.borderRadius = r ? '0' : ''
  c.pg.style.transform = r ? r.pg : ''
  for (const el of [c.h1, c.tl, c.pm]) el.style.transform = r ? 'none' : ''
  for (const el of c.hide) el.style.opacity = r ? '1' : ''
  for (const el of c.shadow) el.style.opacity = r ? '0' : ''
}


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
