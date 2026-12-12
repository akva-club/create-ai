import { memo, useCallback, useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type PointerEvent } from 'react'
import { AskBox, type Release } from './AskBox'
import { Feed } from './Feed'
import { briefDone as savedDone, load, save, type Msg } from '../sessions/persist'
import { EMPTY_BRIEF } from '../briefs/briefForm'
import { SECTIONS, SectionPage, type Section } from './sections'
import { useProject } from '../projects/useProject'
import type { Project } from '../api/types'
import {
  CARD_H, CARD_W, EASE_UI, animateReveal, askFlight, camTransform, cardEls, ease3, farTransform, finished, fitCam, flight, geometry,
  linkPath, linkPoint, measure, reveal, setOpenInline, type Cam, type Geo, type Poses, type Stage,
} from './engine'

const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches
// Sidebar width (--side in app/sidebar.css): the board fits with this margin on both sides.
const side = () => parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--side')) || 0
// Width the panel covers now: the board chat takes the side margin while the panel is collapsed (.side-on, Sidebar.tsx).
const panel = () => (document.documentElement.classList.contains('side-on') ? side() : 0)
// Panel slide time; matches the .side transition (styles/sidebar.css), whose curve is ease3 (EASE_UI).
const SIDE_MS = 300
// On-screen chat block of the board being replaced: a chat switch remounts Board (App.tsx), and the next chat morphs from it.
let lastAsk: DOMRect | null = null
// Its input row (also of a bare start field): the input slides from it between a chat and a new release.
let lastRow: DOMRect | null = null
// And its square send button.
let lastSend: DOMRect | null = null

const Card = memo(function Card({ sec, i, g, data, onOpen, setRef }: { sec: Section; i: number; g: Geo; data: Project | null; onOpen(i: number): void; setRef(i: number, el: HTMLDivElement | null): void }) {
  const [cx, cy] = g.centers[i]
  const tilt = (e: PointerEvent<HTMLDivElement>) => {
    if (document.body.classList.contains('flying')) return
    const r = e.currentTarget.getBoundingClientRect()
    const t = e.currentTarget.firstElementChild as HTMLElement
    const fx = (e.clientX - r.left) / r.width
    const fy = (e.clientY - r.top) / r.height
    t.style.setProperty('--tx', `${(fx - 0.5) * 12}deg`)
    t.style.setProperty('--ty', `${-(fy - 0.5) * 12}deg`)
    // Glare position in card px (CARD_W×CARD_H).
    t.style.setProperty('--mx', `${fx * CARD_W}px`)
    t.style.setProperty('--my', `${fy * CARD_H}px`)
  }
  const untilt = (e: PointerEvent<HTMLDivElement>) => {
    const t = e.currentTarget.firstElementChild as HTMLElement
    t.style.removeProperty('--tx')
    t.style.removeProperty('--ty')
  }
  return (
    <div
      ref={(el) => setRef(i, el)}
      className="bcard"
      style={{ left: cx - CARD_W / 2, top: cy - CARD_H / 2 }}
      role="button"
      tabIndex={0}
      aria-label={`${sec.title}: ${sec.summary(data).tiles.map(([k, v]) => `${k} ${v}`).join(', ')}`}
      onClick={() => onOpen(i)}
      onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && (e.preventDefault(), onOpen(i))}
      onPointerMove={tilt}
      onPointerLeave={untilt}
    >
      <div className="bfloor" />
      <div className="tilt">
        <div className="bshadow" />
        <div className="clip">
          <div className="pg" inert>
            <SectionPage sec={sec} index={i} mini data={data} />
          </div>
        </div>
        <div className="bedge" />
      </div>
    </div>
  )
})

export default function Board() {
  // The stage after a reload comes from the saved session; a restored stage is set at once, without enter animations.
  const [boot] = useState(() => {
    const s = load()
    const release: Release | null = s.release && { ...s.release, file: null, audioUrl: null }
    const ready = !!release && savedDone(s)
    // A saved intake conversation reopens in the brief chat block, so mounting it is no stage change and moves no camera.
    return { release, ready, stage: (ready ? 'board' : release || s.intake ? 'brief' : 'intake') as Stage }
  })
  const [release, setRelease] = useState<Release | null>(boot.release)
  const [g, setG] = useState(() => geometry(innerWidth, innerHeight, boot.stage, side(), panel()))
  // Cards appear only after the brief; before that the board has only the central block.
  const [ready, setReady] = useState(boot.ready)
  const [open, setOpen] = useState<number | null>(null)
  const [landed, setLanded] = useState(false)
  const project = useProject(ready ? (release?.projectId ?? null) : null)

  const far = useRef<HTMLDivElement>(null)
  const tint = useRef<HTMLDivElement>(null)
  const board = useRef<HTMLDivElement>(null)
  const page = useRef<HTMLDivElement>(null)
  const cards = useRef<(HTMLDivElement | null)[]>([])
  const poses = useRef<Poses[]>([])
  const flying = useRef(false)
  const openRef = useRef<number | null>(null)
  const gRef = useRef(g)
  gRef.current = g

  const setRef = useCallback((i: number, el: HTMLDivElement | null) => void (cards.current[i] = el), [])

  const place = (c: Cam) => {
    board.current!.style.transform = camTransform(gRef.current, c)
    far.current!.style.transform = farTransform(gRef.current, c)
  }

  // Poses of page parts in the card: after every layout and after web fonts load.
  useLayoutEffect(() => {
    const run = () =>
      cards.current.forEach((el, i) => {
        if (!el) return
        const p = measure(el.querySelector<HTMLElement>('.sec')!, g)
        poses.current[i] = p
        const pose = (q: { dx: number; dy: number; s: number }) => `translate(${q.dx}px,${q.dy}px) scale(${q.s})`
        el.style.setProperty('--heroExt', `${p.ext}px`)
        el.style.setProperty('--h1', pose(p.h1))
        el.style.setProperty('--tl', pose(p.tl))
        el.style.setProperty('--pm', pose(p.pm))
      })
    run()
    document.fonts.ready.then(run)
  }, [g])

  // Camera: overview, or (if a section is open) a snapshot of the open state; the board "parks" in the overview.
  useLayoutEffect(() => {
    place(g.overview)
    const i = openRef.current
    const c = i != null && cards.current[i]
    if (c) setOpenInline(cardEls(c), g)
  }, [g])

  const stage = useRef<Stage>(boot.stage)
  const camFlight = useRef<Animation[]>([])
  /** Switch the board to a stage, moving the camera smoothly from where it is now; a camera already in place does not move.
   * A flight still running (a chat that closed again at once, e.g. on a failed request) is cancelled, so it cannot hold the old stage's camera. */
  const enter = useCallback((next: Stage, duration: number) => {
    camFlight.current.forEach((x) => x.cancel())
    camFlight.current = []
    const a = gRef.current.overview
    const G = geometry(innerWidth, innerHeight, next, side(), panel())
    stage.current = next
    setG(G)
    const b = G.overview
    if (!duration || reduced() || (a.x === b.x && a.y === b.y && a.s === b.s)) return
    const o = { duration, easing: EASE_UI }
    camFlight.current = [
      board.current!.animate([{ transform: camTransform(G, a) }, { transform: camTransform(G, b) }], o),
      far.current!.animate([{ transform: farTransform(G, a) }, { transform: farTransform(G, b) }], o),
    ]
  }, [])

  // Chat switch into a chat with a release: the chat block slides from the previous chat's place and width to its own.
  // Between a chat and the bare start field (a new release), either way, only the input row moves: from the chat's bottom to the
  // centred field or back. The chat's messages just appear; the field has no chat block to slide from.
  // Taken once per mount: StrictMode's rehearsal cleanup records this block before the effect runs again.
  const previous = useRef<{ ask: DOMRect | null; row: DOMRect | null; send: DOMRect | null } | null>(null)
  useLayoutEffect(() => {
    const b = board.current!
    const el = b.querySelector<HTMLElement>('.ask')!
    previous.current ??= { ask: lastAsk, row: lastRow, send: lastSend }
    const { ask: from, row: fromRow, send: fromSend } = previous.current
    const anims: Animation[] = []
    const bare = el.matches('.intake:not(.talking)')
    const row = el.querySelector<HTMLElement>('.ask-row')
    if (fromRow && (bare || !from) && row && !reduced()) {
      const o = { duration: 450, easing: EASE_UI }
      // Screen px per layout px of the row (camera zoom × block scale); its width is content-box, so padding and border come off.
      const k = row.getBoundingClientRect().width / row.offsetWidth
      const width = getComputedStyle(row).width
      const extra = row.offsetWidth - parseFloat(width)
      anims.push(row.animate([{ width: `${fromRow.width / k - extra}px` }, { width }], o))
      // The row's height follows its field: the field grows or shrinks so the row starts at the previous row's height.
      // The button is never taller than that field, or it would stretch the row.
      const field = row.querySelector<HTMLElement>('input:not([type=file])')
      const fieldFrom = field ? fromRow.height / k - (row.offsetHeight - field.offsetHeight) : Infinity
      if (field) anims.push(field.animate([{ height: `${fieldFrom}px` }, { height: getComputedStyle(field).height }], o))
      const send = row.querySelector<HTMLElement>('.btn-primary')
      if (send && fromSend) {
        const { width: w, height: h } = getComputedStyle(send)
        const side = Math.min(fromSend.height / k, fieldFrom)
        anims.push(send.animate([{ width: `${side}px`, height: `${side}px` }, { width: w, height: h }], o))
      }
      // The start field's frame glow and paperclip exist only there: they fade in with it.
      if (bare) {
        anims.push(row.animate([{ boxShadow: 'none' }, { boxShadow: getComputedStyle(row).boxShadow }], o))
        const clip = row.querySelector<HTMLElement>('.btn-ghost')
        if (clip) {
          const h = getComputedStyle(clip).height
          anims.push(clip.animate([{ opacity: 0, height: `${Math.min(fieldFrom, parseFloat(h))}px` }, { opacity: 1, height: h }], o))
        }
      }
      // Measured with those start sizes applied: a row anchored at its bottom or centred moves when its height changes.
      const to = row.getBoundingClientRect()
      anims.push(row.animate([{ transform: `translate(${(fromRow.left - to.left) / k}px,${(fromRow.top - to.top) / k}px)` }, { transform: 'none' }], o))
    } else if (from && boot.release && !reduced()) {
      const G = gRef.current
      const to = el.getBoundingClientRect()
      const [w, h] = G.ask
      // Block size scales by camera zoom × askQ; its centre moves with the camera zoom only.
      const f = to.width / w
      const s = G.overview.s
      const [dx, dy] = [(from.x + from.width / 2 - to.x - to.width / 2) / s, (from.y + from.height / 2 - to.y - to.height / 2) / s]
      const [wp, hp] = [from.width / f, from.height / f]
      if (Math.abs(from.width - to.width) > 1 || Math.abs(dx * s) > 1) {
        anims.push(el.animate(
          [
            { width: `${wp}px`, height: `${hp}px`, left: `${dx - wp / 2}px`, top: `${dy - hp / 2}px` },
            { width: `${w}px`, height: `${h}px`, left: `${-w / 2}px`, top: `${-h / 2}px` },
          ],
          { duration: 450, easing: EASE_UI },
        ))
      }
    }
    return () => {
      // The block on screen now: the one from mount may have been replaced (start field → release block).
      const now = b.querySelector<HTMLElement>('.ask')
      const chat = now && !now.matches('.intake:not(.talking)')
      lastAsk = chat ? now.getBoundingClientRect() : null
      lastRow = now?.querySelector('.ask-row')?.getBoundingClientRect() ?? null
      lastSend = now?.querySelector('.ask-row .btn-primary')?.getBoundingClientRect() ?? null
      anims.forEach((a) => a.cancel())
    }
  }, [])

  // The brief continues the intake conversation in the same chat: its history opens the brief log.
  const create = useCallback((r: Release, history: Msg[]) => {
    save({ release: { title: r.title, url: r.url, cover: r.cover, source: r.source, artistHint: r.artistHint },
      brief: history.length ? { msgs: history, form: EMPTY_BRIEF, text: '' } : null })
    setRelease(r)
    enter('brief', 900)
  }, [enter])
  // The intake conversation opens in the brief chat block (full height, right of the panel); the bare field keeps the intake layout.
  // 280 ms: the same time the chat block takes to grow out of the field (AskBox.tsx); closing it snaps back like the field does.
  const talk = useCallback((talking: boolean) => {
    const next: Stage = talking ? 'brief' : 'intake'
    if (stage.current !== next) enter(next, talking ? 280 : 0)
  }, [enter])
  const briefDone = useCallback(() => {
    const confirmed = load().release
    if (confirmed) setRelease((current) => current && { ...current, ...confirmed })
    stage.current = 'board'
    setReady(true)
    setG(geometry(innerWidth, innerHeight, 'board', side(), panel()))
  }, [])

  // Enter after the brief: the camera moves smoothly from the release block to the overview, the lines draw, the cards float in
  // from the last quarter of their curve. While this plays, sections do not open (flying): the cards are not in place yet.
  // Layout effect: animations start before the first frame, otherwise the cards are briefly visible in place.
  useLayoutEffect(() => {
    if (!ready || boot.ready || reduced()) return
    const G = gRef.current
    const B = geometry(G.vw, G.vh, 'brief', G.side, G.panel)
    const { cams } = flight(G, B.overview, G.overview)
    const calm = 'cubic-bezier(.3,0,.15,1)' // zero speed at the start, long deceleration
    const anims: Animation[] = [
      board.current!.querySelector('.ask')!.animate(askFlight(B, G, cams), { duration: 2200, easing: 'linear' }),
      board.current!.animate(cams.map((cm) => ({ transform: camTransform(G, cm) })), { duration: 2200, easing: 'linear' }),
      far.current!.animate(cams.map((cm) => ({ transform: farTransform(G, cm) })), { duration: 2200, easing: 'linear' }),
    ]
    board.current!.querySelectorAll<SVGPathElement>('.links path').forEach((p, i) =>
      anims.push(p.animate([{ strokeDashoffset: 1 }, { strokeDashoffset: 0 }], { duration: 1700, delay: 150 + 130 * i, easing: calm, fill: 'backwards' })),
    )
    cards.current.forEach((el, i) => {
      if (!el) return
      const [cx, cy] = G.centers[i]
      const frames = Array.from({ length: 21 }, (_, n) => {
        const t = n / 20
        const [x, y] = linkPoint(cx, cy, 0.75 + 0.25 * t)
        return { transform: `translate(${x - cx}px,${y - cy}px) scale(${0.9 + 0.1 * t})`, opacity: Math.min(1, t / 0.6) }
      })
      anims.push(el.animate(frames, { duration: 1900, delay: 450 + 130 * i, easing: calm, fill: 'backwards' }))
    })
    let live = true
    flying.current = true
    finished(anims).then(() => live && (flying.current = false))
    return () => {
      live = false
      flying.current = false
      anims.forEach((a) => a.cancel())
    }
  }, [ready])

  const showPage = () => {
    const pg = page.current!
    pg.style.display = 'block'
    pg.focus({ preventScroll: true })
    setLanded(true)
  }

  /** snap: no flight, open state at once (direct #p= link / reload). */
  const flyIn = useCallback(async (i: number, snap = false) => {
    const el = cards.current[i]
    if (flying.current || openRef.current != null || !el) return
    flying.current = true
    openRef.current = i
    setOpen(i)
    const G = gRef.current
    const c = cardEls(el)
    const p = poses.current[i]
    page.current!.style.setProperty('--heroExt', `${p.ext}px`)
    document.body.classList.add('flying')
    el.classList.add('open') // above neighbours and rounded via border-radius (board/styles/card.css)

    if (snap || reduced()) {
      setOpenInline(c, G)
      tint.current!.style.opacity = '.18'
      showPage()
      if (!snap) page.current!.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 200 })
      flying.current = false
      return
    }

    const { cams, D } = flight(G, G.overview, fitCam(G, i))
    const lin: KeyframeAnimationOptions = { duration: D, easing: 'linear', fill: 'forwards' }
    board.current!.style.willChange = far.current!.style.willChange = 'transform'
    const anims = [
      board.current!.animate(cams.map((cm) => ({ transform: camTransform(G, cm) })), lin),
      far.current!.animate(cams.map((cm) => ({ transform: farTransform(G, cm) })), lin),
      tint.current!.animate([{ opacity: 0 }, { opacity: 0.18 }], { duration: D, easing: EASE_UI, fill: 'forwards' }),
      ...c.shadow.map((el) => el.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 0.6 * D, easing: EASE_UI, fill: 'forwards' })),
      ...animateReveal(c, G, p, 0, 1, D),
    ]
    await finished(anims)
    setOpenInline(c, G)
    tint.current!.style.opacity = '.18'
    // Parking: while the page covers the board, its transform is the overview one, not ×1/k (otherwise Chrome rasterizes at ×5).
    place(G.overview)
    board.current!.style.willChange = far.current!.style.willChange = ''
    anims.forEach((a) => a.cancel())
    showPage()
    flying.current = false
  }, [])

  const flyOut = useCallback(async () => {
    const i = openRef.current
    const el = i != null ? cards.current[i] : null
    if (flying.current || i == null || !el) return
    flying.current = true
    const pg = page.current!
    if (pg.scrollTop > 0) {
      pg.scrollTo({ top: 0, behavior: reduced() ? 'auto' : 'smooth' })
      await new Promise((r) => {
        pg.addEventListener('scrollend', r, { once: true })
        setTimeout(r, 600)
      })
    }
    setLanded(false)
    const G = gRef.current
    const c = cardEls(el)
    const done = () => {
      setOpenInline(c, null)
      pg.style.display = ''
      tint.current!.style.opacity = '0'
      place(G.overview)
      document.body.classList.remove('flying')
      el.classList.remove('open')
      openRef.current = null
      setOpen(null)
      flying.current = false
    }

    if (reduced()) {
      await pg.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 200 }).finished
      return done()
    }

    const a = fitCam(G, i)
    const { cams, D } = flight(G, a, G.overview)
    const [cl, ct] = [G.centers[i][0] - CARD_W / 2, G.centers[i][1] - CARD_H / 2]
    const lin: KeyframeAnimationOptions = { duration: D, easing: 'linear', fill: 'forwards' }
    for (const el of c.shadow) el.style.opacity = ''
    board.current!.style.willChange = far.current!.style.willChange = 'transform'
    const anims = [
      board.current!.animate(cams.map((cm) => ({ transform: camTransform(G, cm) })), lin),
      far.current!.animate(cams.map((cm) => ({ transform: farTransform(G, cm) })), lin),
      // The live page rides over its thumbnail and fades out by 55% of the flight.
      pg.animate(
        cams.map((cm) => ({ transform: `translate(${G.vw / 2 + (cl - cm.x) * cm.s}px,${G.vh / 2 + (ct - cm.y) * cm.s}px) scale(${cm.s * G.k})` })),
        lin,
      ),
      pg.animate([{ opacity: 1, offset: 0 }, { opacity: 1, offset: 0.25 }, { opacity: 0, offset: 0.55 }, { opacity: 0, offset: 1 }], lin),
      tint.current!.animate([{ opacity: 0.18 }, { opacity: 0 }], { duration: D, easing: EASE_UI, fill: 'forwards' }),
      ...animateReveal(c, G, poses.current[i], 1, 0, 0.75 * D, 0.25 * D),
    ]
    await finished(anims)
    done()
    board.current!.style.willChange = far.current!.style.willChange = ''
    anims.forEach((x) => x.cancel())
  }, [])

  // URL: #p=<section>. Before opening, push a board entry to history so "Back" leads to the board.
  const openSection = useCallback(
    (i: number) => {
      if (flying.current || openRef.current != null) return
      history.pushState({ p: SECTIONS[i].id }, '', `#p=${SECTIONS[i].id}`)
      flyIn(i)
    },
    [flyIn],
  )
  const back = useCallback(() => {
    if (flying.current) return
    if (history.state?.p) history.back()
    else {
      history.replaceState(null, '', location.pathname)
      flyOut()
    }
  }, [flyOut])

  useEffect(() => {
    // #p= on load: the section opens with snap if the board already exists (brief done), otherwise the hash is removed.
    // A direct link without our history entry: push a board entry under it so "Back"/Esc lead to the board.
    // openRef: StrictMode runs the effect twice; the second time the section is already open.
    if (openRef.current == null) {
      const p = /^#p=(.+)$/.exec(location.hash)?.[1]
      const j = SECTIONS.findIndex((s) => s.id === p)
      if (j >= 0 && cards.current[j]) {
        if (history.state?.p !== p) {
          history.replaceState(null, '', location.pathname)
          history.pushState({ p }, '', `#p=${p}`)
        }
        flyIn(j, true)
      } else if (location.hash) history.replaceState(null, '', location.pathname)
    }
    const onPop = () => {
      if (flying.current) return // deliberate simplification: popstate during a flight is ignored
      const j = SECTIONS.findIndex((s) => s.id === history.state?.p)
      if (j >= 0 && openRef.current == null) flyIn(j)
      else if (j < 0 && openRef.current != null) flyOut()
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && openRef.current != null && !document.querySelector('dialog[open]')) back()
    }
    // Panel toggle (same window size): the board re-fits frame by frame together with the sliding panel, not in one jump.
    let raf = 0
    const onResize = () => {
      cancelAnimationFrame(raf)
      const G = gRef.current
      const [from, to] = [G.side, side()]
      const [p0, p1] = [G.panel, panel()]
      // Dragging the panel edge (.side-resizing, Sidebar.tsx): the board follows the pointer at once, without easing.
      const dragging = document.documentElement.classList.contains('side-resizing')
      if ((from === to && p0 === p1) || dragging || G.vw !== innerWidth || G.vh !== innerHeight || reduced()) return setG(geometry(innerWidth, innerHeight, stage.current, to, p1))
      const t0 = performance.now()
      const el = document.querySelector('.side')
      // The chat follows the panel's real edge, read each frame: a parallel timer lags the CSS transition by a frame.
      // The loop ends when the panel reaches its place, not by time: a slow first frame would otherwise snap the chat ahead of it.
      const covered = () => (el ? Math.min(Math.max(el.getBoundingClientRect().right, Math.min(p0, p1)), Math.max(p0, p1)) : p1)
      const step = (now: number) => {
        const t = Math.min(1, (now - t0) / SIDE_MS)
        const p = covered()
        const done = (t >= 1 && Math.abs(p - p1) < 0.5) || now - t0 > 4 * SIDE_MS
        setG(geometry(innerWidth, innerHeight, stage.current, from + (to - from) * ease3(t), done ? p1 : p))
        if (!done) raf = requestAnimationFrame(step)
      }
      step(t0)
    }
    addEventListener('popstate', onPop)
    addEventListener('keydown', onKey)
    addEventListener('resize', onResize)
    return () => {
      removeEventListener('popstate', onPop)
      removeEventListener('keydown', onKey)
      removeEventListener('resize', onResize)
      cancelAnimationFrame(raf)
    }
  }, [flyIn, flyOut, back])

  const r0 = reveal(g, 0)
  const vars = {
    '--cardW': `${CARD_W}px`,
    '--cardH': `${CARD_H}px`,
    '--vw': `${g.vw}px`,
    '--vh': `${g.vh}px`,
    '--miniW': `${g.miniW}px`,
    '--miniH': `${g.miniH}px`,
    '--sx0': r0.sx,
    '--sy0': r0.sy,
    '--pgx0': g.k / r0.sx,
    '--pgy0': g.k / r0.sy,
    '--r0': r0.radius,
    '--ck': 1 / g.k,
    '--askW': `${g.ask[0]}px`,
    '--askH': `${g.ask[1]}px`,
    '--askQ': g.askQ,
    '--chatPad': `${g.pad}px`,
    // On-screen zoom of the release block: its paddings divide by it to match the panel's (brief.css).
    '--chatZ': g.askQ * g.overview.s,
  } as CSSProperties

  return (
    <div className="app" style={vars}>
      <div className="viewport">
        <Feed />
        <div className="far" ref={far} />
        <div className="tint" ref={tint} />
        <div className="board" ref={board}>
          <div className="grid" />
          {ready && (
            <svg className="links" width="1" height="1" aria-hidden>
              {g.centers.map(([cx, cy], i) => (
                <path key={i} d={linkPath(cx, cy)} pathLength={1} />
              ))}
            </svg>
          )}
          <AskBox
            release={release}
            onCreate={create}
            onBriefDone={briefDone}
            onTalking={talk}
          />
          {ready && SECTIONS.map((s, i) => <Card key={s.id} sec={s} i={i} g={g} data={project.project} onOpen={openSection} setRef={setRef} />)}
        </div>
        <div className="vignette" />
      </div>
      <div className="page" ref={page} tabIndex={-1} role="region" aria-label={open != null ? SECTIONS[open].title : undefined}>
        {open != null && <SectionPage sec={SECTIONS[open]} index={open} landed={landed} onBack={back} project={project} />}
      </div>
    </div>
  )
}
