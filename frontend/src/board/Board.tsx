import { memo, useCallback, useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type PointerEvent, type ReactNode, type TouchEvent } from 'react'
import { flushSync } from 'react-dom'
import { ArrowLeft } from 'lucide-react'
import { AskBox } from './AskBox'
import { morphRow, rowPlace, type RowPlace } from './rowMorph'
import { Feed } from './Feed'
import { sidebarWidths } from '../app/Sidebar'
import { crossFadeArt, syncArt } from './HeroArt'
import { load, save, type SavedRelease } from '../sessions/persist'
import { SECTIONS, SectionPage, type Section } from './sections'
import { useProject } from '../projects/useProject'
import { useBoardVideo } from '../videos/VideoActivity'
import type { BriefRevision, BriefSection, Project, ReleaseBrief } from '../api/types'
import { useReleaseChat } from '../intake/ReleaseChat'
import {
  CARD_W, CHAT_MOVE, EASE_UI, SPLIT_WIDTH, animateReveal, askFrame, camPath, camTransform, cardEls, deckTransform, ease3, farTransform, finished, fitCam, flight, geometry,
  linkPath, linkPoint, measure, reveal, setOpenInline, sleevePoses, dealSleeves, type Cam, type Geo, type Poses, type Stage,
} from './engine'

/** Compact cards have no board camera moves, even when motion is enabled; their card flight is phoneFlight. */
const reduced = (): boolean => innerWidth < SPLIT_WIDTH || matchMedia('(prefers-reduced-motion: reduce)').matches
/** Compact cards with motion on: the same flight as the wide board, with a camera in screen px over the stacked grid. */
const phoneFlight = (): boolean => innerWidth < SPLIT_WIDTH && !matchMedia('(prefers-reduced-motion: reduce)').matches
/** Phone camera at rest: the grid as laid out. */
const restCam = (G: Geo): Cam => ({ x: G.vw / 2, y: G.vh / 2, s: 1 })
/** Phone camera on a card (its on-screen box at rest): the card's top left at the screen origin and the page at 1:1. */
function phoneCardCam(G: Geo, card: DOMRect): Cam {
  const s = CARD_W / (card.width * G.k)
  return { x: card.left + G.vw / (2 * s), y: card.top + G.vh / (2 * s), s }
}
/** Deck transform (origin 0 0, board.css) that shows the grid, whose box at rest is d, through the phone camera c. */
const phoneDeck = (G: Geo, d: DOMRect, c: Cam): string =>
  `translate(${G.vw / 2 - d.left + c.s * (d.left - c.x)}px,${G.vh / 2 - d.top + c.s * (d.top - c.y)}px) scale(${c.s})`
// Panel slide time; matches the .side transition (styles/sidebar.css), whose curve is ease3 (EASE_UI).
const SIDE_MS = 300
// On-screen chat block of the board being replaced: a chat switch remounts Board (App.tsx), and the next chat morphs from it.
let lastAsk: DOMRect | null = null
// Its input row (also of a bare start field): the input slides from it between a chat and a new release.
let lastRow: RowPlace | null = null

/** Present a section guide or its live figures as one keyboard-accessible board card. */
const Card = memo(function Card({ sec, i, g, data, brief, preview, onOpen, setRef }: {
  sec: Section
  i: number
  g: Geo
  data: Project | null
  brief: ReleaseBrief | BriefRevision | null
  preview: boolean
  onOpen(i: number): void
  setRef(i: number, el: HTMLDivElement | null): void
}): ReactNode {
  const [cx, cy] = g.centers[i]
  /** Tilt the card face up to six degrees around each axis using the stationary button bounds. */
  const tilt = (e: PointerEvent<HTMLDivElement>): void => {
    if (e.pointerType === 'touch' || reduced() || document.body.classList.contains('flying')) return
    const { left, top, width, height } = e.currentTarget.getBoundingClientRect()
    const x = ((e.clientX - left) / width - 0.5) * 12
    const y = ((e.clientY - top) / height - 0.5) * 12
    e.currentTarget.style.setProperty('--card-tilt', `perspective(900px) rotateX(${-y}deg) rotateY(${x}deg)`)
  }
  // Header glyphs speed up under the pointer; updatePlaybackRate keeps their place, unlike a new animation-duration.
  const drift = (e: PointerEvent<HTMLDivElement>, rate: number) =>
    e.currentTarget.querySelector('.ha-card')?.getAnimations({ subtree: true }).forEach((a) => a.updatePlaybackRate(rate))
  return (
    <div
      ref={(el) => setRef(i, el)}
      className="bcard"
      style={{ left: cx - CARD_W / 2, top: cy - g.cardH / 2 }}
      role="button"
      tabIndex={0}
      aria-label={preview ? `${sec.title} quick guide. ${sec.desc}` : `${sec.title}: ${sec.summary(data, brief).tiles.map(([k, v]) => `${k} ${v}`).join(', ')}`}
      onClick={() => onOpen(i)}
      onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && (e.preventDefault(), onOpen(i))}
      onPointerEnter={(e) => drift(e, 1.8)}
      onPointerMove={tilt}
      onPointerLeave={(e) => {
        e.currentTarget.style.removeProperty('--card-tilt')
        drift(e, 1)
      }}
    >
      <div className="bfloor" />
      <div className="card-face">
        <div className="bshadow" />
        <div className="clip">
          <div className="pg" inert>
            <SectionPage sec={sec} mini data={data} brief={brief} preview={preview} />
          </div>
        </div>
      </div>
    </div>
  )
})

export default function Board() {
  // The stage after a reload comes from the saved session; a restored stage is set at once, without enter animations.
  const [boot] = useState(() => {
    const s = load()
    const release = s.release
    // A release without a project still shows the start field (AskBox), which stays centred on the window.
    return { release, stage: (release?.projectId ? 'brief' : 'intake') as Stage }
  })
  const [release, setRelease] = useState<SavedRelease | null>(boot.release)
  const [g, setG] = useState(() => geometry(innerWidth, innerHeight, boot.stage, ...sidebarWidths()))
  // The same deck opens for a brief and for an unsaved preview.
  const project = useProject(release?.projectId ?? null)
  // Keep the project fresh even while another section is open.
  useBoardVideo(project, (onArrival): void => navigate('video', onArrival))
  const [ready, setReady] = useState(false)
  const chat = useReleaseChat(project.reload)
  const result = chat.conversation?.result
  const proposed = result?.source?.url === release?.url && result?.projectId === release?.projectId ? result?.brief : null
  const saved = project.project?.id === release?.projectId ? project.project?.brief : null
  const brief = saved ?? proposed ?? null
  const hasBrief = !!brief
  const preview = ready && !hasBrief && !release?.projectId
  const canAddLink = preview && !chat.account
  const [open, setOpen] = useState<number | null>(null)
  const [landed, setLanded] = useState(false)
  const [focusPlan, setFocusPlan] = useState(false)

  const far = useRef<HTMLDivElement>(null)
  const tint = useRef<HTMLDivElement>(null)
  const board = useRef<HTMLDivElement>(null)
  // Phone layout: the chat and the cards are two snapped screens of one scroll; the toggle shows the other one.
  const [onCards, setOnCards] = useState(false)
  const deck = useRef<HTMLDivElement>(null)
  const page = useRef<HTMLDivElement>(null)
  const cards = useRef<(HTMLDivElement | null)[]>([])
  const poses = useRef<Poses[]>([])
  const flying = useRef(false)
  const openRef = useRef<number | null>(null)
  // Keep the last navigation request while the board or a section is moving.
  const switching = useRef<(() => void) | null>(null)
  const pendingTab = useRef<(() => void) | null>(null)
  /** Run the last requested action once the destination has settled. */
  const finishTransition = useCallback((): void => {
    flying.current = false
    const next = pendingTab.current
    pendingTab.current = null
    next?.()
  }, [])
  const gRef = useRef(g)
  gRef.current = g

  const setRef = useCallback((i: number, el: HTMLDivElement | null) => void (cards.current[i] = el), [])

  // Poses of page parts in the card: after every layout and after web fonts load.
  useLayoutEffect(() => {
    const run = () => {
      const secs = cards.current.map((el) => el?.querySelector<HTMLElement>('.sec') ?? null)
      // One title scale for all cards: the one that fits the longest title.
      const s = Math.min(...secs.flatMap((sec) => (sec ? [measure(sec, g).h1.s] : [])))
      cards.current.forEach((el, i) => {
        const sec = secs[i]
        if (!el || !sec) return
        const p = measure(sec, g, s)
        poses.current[i] = p
        const pose = (q: { dx: number; dy: number; s: number }) => `translate(${q.dx}px,${q.dy}px) scale(${q.s})`
        el.style.setProperty('--heroExt', `${p.ext}px`)
        el.style.setProperty('--h1', pose(p.h1))
        el.style.setProperty('--tl', p.tl ? pose(p.tl) : null)
        el.style.setProperty('--pm', pose(p.pm))
      })
    }
    run()
    document.fonts.ready.then(run)
  }, [g, ready, preview])

  // The board stays at the overview while the deck moves independently.
  useLayoutEffect((): void => {
    board.current!.style.transform = camTransform(g, g.overview)
    far.current!.style.transform = farTransform(g, g.overview)
    const i = openRef.current
    const c = i != null && cards.current[i]
    if (c) setOpenInline(cardEls(c), g)
  }, [g])

  // Chat switch into a chat with a release: the chat block slides from the previous chat's place and width to its own.
  // Between a chat and the bare start field (a new release), either way, only the input row moves: from the chat's bottom to the
  // centred field or back. The chat's messages just appear; the field has no chat block to slide from.
  // Taken once per mount: StrictMode's rehearsal cleanup records this block before the effect runs again.
  // The block's own geometry is known only once the stage is: while the project loads the chat is in the wide brief layout,
  // which the board layout replaces if it has a brief. Until then the block stays at the previous chat's place, then slides.
  // A brief already known (the saved conversation) fixes the stage: the project load must not hold the block under the board camera.
  const loading = !!release?.projectId && !project.project && !project.error
  const settled = hasBrief ? ready : !loading
  const previous = useRef<{ ask: DOMRect | null; row: RowPlace | null } | null>(null)
  const pending = useRef<DOMRect | null>(null)
  const hold = useRef<Animation | null>(null)
  const pendingRow = useRef<RowPlace | null>(null)
  const rowHold = useRef<Animation[]>([])
  const anims = useRef<Animation[]>([])
  /** Keyframe that puts the block element el, now in its own place, at the on-screen box from under the current camera. */
  const blockAt = (el: HTMLElement, from: DOMRect): Keyframe => {
    const G = gRef.current
    const to = el.getBoundingClientRect()
    // Block size scales by camera zoom × askQ; its centre moves with the camera zoom only.
    const f = to.width / G.ask[0]
    const s = G.overview.s
    const [dx, dy] = [(from.x + from.width / 2 - to.x - to.width / 2) / s, (from.y + from.height / 2 - to.y - to.height / 2) / s]
    const [wp, hp] = [from.width / f, from.height / f]
    return { width: `${wp}px`, height: `${hp}px`, left: `${dx - wp / 2}px`, top: `${dy - hp / 2}px` }
  }
  useLayoutEffect(() => {
    const b = board.current!
    const el = b.querySelector<HTMLElement>('.ask')!
    previous.current ??= { ask: lastAsk, row: lastRow }
    const { ask: from, row: fromRow } = previous.current
    const bare = el.matches('form.intake')
    const row = el.querySelector<HTMLElement>('.ask-row')
    if (fromRow && (bare || !from) && row && !reduced()) {
      if (settled) anims.current.push(...morphRow(row, fromRow, CHAT_MOVE))
      else {
        // Measured under the final camera once the stage is known; until then the row holds at its start.
        pendingRow.current = fromRow
        rowHold.current = morphRow(row, fromRow, { duration: 0, fill: 'forwards' })
      }
    } else if (from && boot.release && !reduced()) {
      pending.current = from
      if (!settled) hold.current = el.animate([blockAt(el, from)], { duration: 0, fill: 'forwards' })
    }
    return () => {
      // The block on screen now: the one from mount may have been replaced (start field → release block).
      const now = b.querySelector<HTMLElement>('.ask')
      const chat = now && !now.matches('form.intake')
      lastAsk = chat ? now.getBoundingClientRect() : null
      const nowRow = now?.querySelector('.ask-row')
      lastRow = nowRow ? rowPlace(nowRow) : null
      hold.current?.cancel()
      rowHold.current.forEach((a) => a.cancel())
      anims.current.forEach((a) => a.cancel())
      anims.current = []
    }
  }, [])
  // Stage known: the block slides from the previous chat's place to its final one, never through the brief layout.
  useLayoutEffect(() => {
    if (!settled) return
    const rowFrom = pendingRow.current
    if (rowFrom) {
      pendingRow.current = null
      rowHold.current.forEach((a) => a.cancel())
      rowHold.current = []
      const row = board.current!.querySelector<HTMLElement>('.ask .ask-row')
      if (row) anims.current.push(...morphRow(row, rowFrom, CHAT_MOVE))
    }
    const from = pending.current
    if (!from) return
    pending.current = null
    hold.current?.cancel()
    const el = board.current!.querySelector<HTMLElement>('.ask')!
    const to = el.getBoundingClientRect()
    if (Math.abs(from.width - to.width) <= 1 && Math.abs(from.x - to.x) <= 1 && Math.abs(from.y - to.y) <= 1) return
    const [w, h] = gRef.current.ask
    anims.current.push(el.animate([blockAt(el, from), { width: `${w}px`, height: `${h}px`, left: `${-w / 2}px`, top: `${-h / 2}px` }], CHAT_MOVE))
  }, [settled])

  const stage = useRef<Stage>(boot.stage)
  const submitted = useRef<RowPlace | null>(null)
  const create = useCallback((r: SavedRelease) => {
    const row = board.current?.querySelector('.ask-row')
    submitted.current = row ? rowPlace(row) : null
    save({ release: r })
    stage.current = 'brief'
    setRelease(r)
    setG(geometry(innerWidth, innerHeight, 'brief', ...sidebarWidths()))
  }, [])
  /** Remove the section overlay on return to the deck or when a draft replaces the preview. */
  const closePage = useCallback((): void => {
    page.current!.style.display = ''
    tint.current!.style.opacity = '0'
    document.body.classList.remove('flying', 'page-over')
    openRef.current = null
    setLanded(false)
    setOpen(null)
  }, [])
  /** Give a new draft the full viewport even if the user submitted from beside an open guide. */
  const talk = useCallback((open: boolean): void => {
    if (stage.current === 'board') {
      pendingTab.current = null
      flying.current = false
      setReady(false)
      setOnCards(false)
      if (openRef.current !== null) {
        closePage()
        if (history.state?.p) history.back()
      }
    }
    stage.current = open ? 'brief' : 'intake'
    setG(geometry(innerWidth, innerHeight, stage.current, ...sidebarWidths()))
  }, [closePage])
  // Skipping the brief shows the cards only for this page load.
  const showBoard = useCallback(() => {
    stage.current = 'board'
    setReady(true)
    setG(geometry(innerWidth, innerHeight, 'board', ...sidebarWidths()))
  }, [])
  // On a phone, skipping scrolls on to the Board screen; the chat it leaves matches the start screen's layout.
  const skipBrief = useCallback(() => {
    showBoard()
    if (innerWidth < SPLIT_WIDTH) requestAnimationFrame(() => deck.current?.scrollIntoView({ block: 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' }))
  }, [showBoard])
  useLayoutEffect(() => {
    if (hasBrief) showBoard()
  }, [hasBrief, showBoard])

  // Enter after the brief: the camera moves smoothly from the release block to the overview, the lines draw, the cards float in
  // from the last quarter of their curve. Navigation waits until the cards are in place.
  // Layout effect: animations start before the first frame, otherwise the cards are briefly visible in place.
  useLayoutEffect(() => {
    if (!ready || boot.release || reduced()) return
    const G = gRef.current
    const B = geometry(G.vw, G.vh, 'brief', G.side, G.panel)
    const cam = camPath(G, B.overview, G.overview)
    const calm = 'cubic-bezier(.3,0,.15,1)' // zero speed at the start, long deceleration
    // Camera, far layer and chat move from one frame loop: the chat counters the camera's zoom and pan, so separate
    // animations (compositor vs main thread, keyframe interpolation) would let it shake against the board.
    const [bd, fr, ask] = [board.current!, far.current!, board.current!.querySelector<HTMLElement>('.ask')!]
    const [bd0, fr0] = [bd.style.transform, fr.style.transform]
    const keys = ['width', 'height', 'left', 'top', 'transform'] as const
    const settle = () => {
      bd.style.transform = bd0
      fr.style.transform = fr0
      keys.forEach((k) => ask.style.removeProperty(k))
    }
    let raf = 0
    let landed = () => {}
    const moved = new Promise<void>((done) => (landed = done))
    const t0 = performance.now()
    const step = (now: number) => {
      const t = Math.min(1, (now - t0) / 1400)
      const e = ease3(t)
      const c = cam(e)
      bd.style.transform = camTransform(G, c)
      fr.style.transform = farTransform(G, c)
      Object.assign(ask.style, askFrame(B, G, c, e))
      if (t < 1) raf = requestAnimationFrame(step)
      else {
        settle()
        landed()
      }
    }
    step(t0)
    const anims: Animation[] = []
    const row = board.current?.querySelector<HTMLElement>('.release-chat .ask-row')
    if (submitted.current && row) anims.push(...morphRow(row, submitted.current, CHAT_MOVE))
    board.current!.querySelectorAll<SVGPathElement>('.links path').forEach((p, i) =>
      anims.push(p.animate([{ strokeDashoffset: 1 }, { strokeDashoffset: 0 }], { duration: 1050, delay: 80 + 80 * i, easing: calm, fill: 'backwards' })),
    )
    cards.current.forEach((el, i) => {
      if (!el) return
      const [cx, cy] = G.centers[i]
      const frames = Array.from({ length: 21 }, (_, n) => {
        const t = n / 20
        const [x, y] = linkPoint(cx, cy, 0.75 + 0.25 * t)
        return { transform: `translate(${x - cx}px,${y - cy}px) scale(${0.9 + 0.1 * t})`, opacity: Math.min(1, t / 0.6) }
      })
      anims.push(el.animate(frames, { duration: 1150, delay: 220 + 80 * i, easing: calm, fill: 'backwards' }))
    })
    let live = true
    flying.current = true
    Promise.all([finished(anims), moved]).then(() => live && finishTransition())
    return () => {
      live = false
      flying.current = false
      cancelAnimationFrame(raf)
      settle()
      anims.forEach((a) => a.cancel())
    }
  }, [ready, finishTransition])

  /** Keep focus in the chat if the user started typing during the flight. */
  const showPage = (): void => {
    const pg = page.current!
    pg.style.display = 'block'
    // The page backdrop takes over from the one the card carried through the flight, at the same frame.
    const card = cards.current[openRef.current!]
    syncArt(card?.querySelector('.hero-art:not(.ha-card)'), pg.querySelector('.hero-art'))
    document.body.classList.add('page-over') // the page covers the board: card glyphs pause (board/styles/page.css)
    if (!board.current!.querySelector('.ask:focus-within')) pg.focus({ preventScroll: true })
    setLanded(true)
  }

  /** The camera moves of a flight: the wide board's deck and parallax layer, or only the phone grid (box at rest from phone). */
  const cameraFlight = (cams: Cam[], phone: DOMRect | null, lin: KeyframeAnimationOptions): Animation[] => {
    const G = gRef.current
    if (phone) {
      const d = deck.current!.getBoundingClientRect()
      return [deck.current!.animate(cams.map((cm) => ({ transform: phoneDeck(G, d, cm) })), lin)]
    }
    return [
      deck.current!.animate(cams.map((cm) => ({ transform: deckTransform(G, cm) })), lin),
      far.current!.animate(cams.map((cm) => ({ transform: farTransform(G, cm) })), lin),
    ]
  }

  /** snap: no flight, open state at once (direct #p= link / reload). */
  const flyIn = useCallback(async (i: number, snap = false) => {
    const el = cards.current[i]
    if (flying.current || openRef.current != null || !el) return
    flying.current = true
    openRef.current = i
    setFocusPlan(false)
    setOpen(i)
    const G = gRef.current
    const c = cardEls(el)
    const fan = sleevePoses(el)
    document.body.classList.add('flying')
    el.classList.add('open') // above neighbours and rounded via border-radius (board/styles/card.css)
    // The header tabs (page.css) start sliding in at this delay: halfway through the flight, at once without one.
    const app = page.current!.parentElement!
    app.style.setProperty('--tabsAt', '0ms')
    app.style.removeProperty('--landIn')

    if (snap || (reduced() && !phoneFlight())) {
      setOpenInline(c, G)
      tint.current!.style.opacity = '.18'
      showPage()
      if (!snap) page.current!.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 200 })
      flying.current = false
      return
    }

    const phone = phoneFlight() ? el.getBoundingClientRect() : null
    const { cams, D } = phone ? flight(G, restCam(G), phoneCardCam(G, phone)) : flight(G, G.overview, fitCam(G, i))
    app.style.setProperty('--tabsAt', `${D / 2}ms`)
    // The content mounts halfway (arrive below), a frame or two late, and its entrance (page.css) ends before the card lands,
    // so it never settles after.
    app.style.setProperty('--landIn', `${D / 2 - 100}ms`)
    const lin: KeyframeAnimationOptions = { duration: D, easing: 'linear', fill: 'forwards' }
    deck.current!.style.willChange = far.current!.style.willChange = 'transform'
    const anims = [
      ...cameraFlight(cams, phone, lin),
      tint.current!.animate([{ opacity: 0 }, { opacity: 0.18 }], { duration: D, easing: EASE_UI, fill: 'forwards' }),
      ...animateReveal(c, G, poses.current[i], 0, 1, D),
      ...crossFadeArt(el, D, true),
      ...dealSleeves(el, fan, D, true),
    ]
    // Halfway through the flight the section content mounts in the page, which shows only it (.arriving, page.css):
    // each frame it rides on the card body and is clipped to the card, so it lands with the card instead of after it.
    const pg = page.current!
    const cardMain = el.querySelector<HTMLElement>('.page-main')!
    let follow = 0
    // The content's own box, read once before the first transform: fractional, unlike offsetTop/offsetWidth, so it lands on the card to the subpixel.
    let base: DOMRect | null = null
    const ride = (): void => {
      const main = pg.querySelector<HTMLElement>('.page-main')
      if (main) {
        // All reads before the writes: one style and layout pass per frame.
        base ??= main.getBoundingClientRect()
        const r = cardMain.getBoundingClientRect()
        const k = c.clip.getBoundingClientRect()
        main.style.transform = `translate(${r.left - base.left}px,${r.top - base.top}px) scale(${r.width / base.width})`
        pg.style.clipPath = `inset(${k.top}px ${innerWidth - k.right}px ${innerHeight - k.bottom}px ${k.left - G.pageLeft}px)`
      }
      follow = requestAnimationFrame(ride)
    }
    const arrive = setTimeout(() => {
      if (!el.isConnected) return
      pg.classList.add('arriving')
      pg.style.display = 'block'
      setLanded(true)
      ride()
    }, D / 2)
    await finished(anims)
    clearTimeout(arrive)
    cancelAnimationFrame(follow)
    pg.classList.remove('arriving')
    pg.style.clipPath = ''
    const main = pg.querySelector<HTMLElement>('.page-main')
    if (main) main.style.transform = ''
    if (deck.current) deck.current.style.willChange = far.current!.style.willChange = ''
    anims.forEach((a) => a.cancel())
    if (!el.isConnected) return
    setOpenInline(c, gRef.current)
    tint.current!.style.opacity = '.18'
    showPage()
    finishTransition()
  }, [finishTransition])

  const flyOut = useCallback(async () => {
    const i = openRef.current
    const el = i != null ? cards.current[i] : null
    if (flying.current || i == null || !el) return
    flying.current = true
    pendingTab.current = null
    const pg = page.current!
    if (pg.scrollTop > 0) {
      pg.scrollTo({ top: 0, behavior: reduced() ? 'auto' : 'smooth' })
      await new Promise((r) => {
        pg.addEventListener('scrollend', r, { once: true })
        setTimeout(r, 600)
      })
    }
    // The section content and the back button fade out as the flight starts instead of vanishing; they unmount with the page in done().
    pg.querySelector('.page-content')?.animate([{ opacity: 0 }], { duration: 220, easing: EASE_UI, fill: 'forwards' })
    el.classList.add('closing') // the backdrop state at the end of the return flight (crossFadeArt, board/styles/page.css)
    const G = gRef.current
    const c = cardEls(el)
    syncArt(pg.querySelector('.hero-art'), el.querySelector('.hero-art:not(.ha-card)'))
    document.body.classList.remove('page-over') // card glyphs run again, this card's from the page's frame
    const done = (): void => {
      if (!el.isConnected) return
      setOpenInline(c, null)
      el.classList.remove('open', 'closing')
      closePage()
      finishTransition()
    }

    if (reduced() && !phoneFlight()) {
      await pg.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 200 }).finished
      return done()
    }

    const phone = phoneFlight() ? el.getBoundingClientRect() : null
    const { cams, D } = phone ? flight(G, phoneCardCam(G, phone), restCam(G)) : flight(G, fitCam(G, i), G.overview)
    // Within the first half of the flight the header tabs slide back up, last one first, and the back button slides out left.
    const tabs = [...document.querySelectorAll<HTMLElement>('.sec-tabs .sec-tab')]
    const step = 40
    const up = Math.max(150, D / 2 - (tabs.length - 1) * step)
    // Not cancelled at the end: they unmount with the page, and a cancel would show them for one frame first.
    document
      .querySelector('.sec-back')
      ?.animate([{ translate: 'calc(-100% - 60px) 0' }], { duration: D / 2, easing: EASE_UI, fill: 'forwards' })
    tabs.forEach((t, n) =>
      t.animate([{ translate: '0 -120%' }], { duration: up, delay: (tabs.length - 1 - n) * step, easing: EASE_UI, fill: 'forwards' }),
    )
    // The card's top left in camera space and its px per card px: board px on the wide board, screen px on the phone grid.
    const [cl, ct] = phone ? [phone.left, phone.top] : [G.centers[i][0] - CARD_W / 2, G.centers[i][1] - G.cardH / 2]
    const unit = phone ? phone.width / CARD_W : 1
    const lin: KeyframeAnimationOptions = { duration: D, easing: 'linear', fill: 'forwards' }
    deck.current!.style.willChange = far.current!.style.willChange = 'transform'
    const anims = [
      ...cameraFlight(cams, phone, lin),
      // The live page rides over its thumbnail and fades out by 55% of the flight.
      pg.animate(
        cams.map((cm) => ({ transform: `translate(${G.vw / 2 - G.pageLeft + (cl - cm.x) * cm.s}px,${G.vh / 2 + (ct - cm.y) * cm.s}px) scale(${cm.s * G.k * unit})` })),
        lin,
      ),
      pg.animate([{ opacity: 1, offset: 0 }, { opacity: 1, offset: 0.25 }, { opacity: 0, offset: 0.55 }, { opacity: 0, offset: 1 }], lin),
      tint.current!.animate([{ opacity: 0.18 }, { opacity: 0 }], { duration: D, easing: EASE_UI, fill: 'forwards' }),
      ...animateReveal(c, G, poses.current[i], 1, 0, 0.75 * D, 0.25 * D),
      ...crossFadeArt(el, D, false),
      ...dealSleeves(el, sleevePoses(el), D, false),
    ]
    await finished(anims)
    if (!deck.current) return
    deck.current.style.willChange = far.current!.style.willChange = ''
    anims.forEach((x) => x.cancel())
    done()
  }, [closePage, finishTransition])

  /** Slide between two mounted cards without adding a history entry. */
  const switchSection = useCallback(
    async (i: number, j: number): Promise<void> => {
      const old = cards.current[i]!
      flying.current = true
      history.replaceState({ p: SECTIONS[j].id }, '', `#p=${SECTIONS[j].id}`)
      const pg = page.current!
      const dir = j > i ? 1 : -1
      const still = reduced()
      // A static copy of the current section stays under the new one, whose content slides in over it from beyond the screen
      // edge: from the bottom for a tab to the right, from the top for one to the left; the copy's content drifts the other
      // way a little and the copy is removed after.
      const top = pg.scrollTop
      const cur = pg.querySelector<HTMLElement>('.sec')!
      const prev = still ? null : (cur.cloneNode(true) as HTMLElement)
      // The copy's header glyphs would restart their drift: keep each animation's time to put it back on the copy.
      const art = (root: HTMLElement) => [...root.querySelectorAll<HTMLElement>('.hero-art *')]
      const times = still ? [] : art(cur).map((el) => el.getAnimations().map((a) => a.currentTime))
      setOpenInline(cardEls(old), null)
      old.classList.remove('open')
      openRef.current = null
      flying.current = false
      // Synchronous render: the slide starts on the new section, not on a frame of the old one.
      flushSync(() => flyIn(j, true))
      // The content moves only with the slide below: its own entrance fade (page.css) would replay over it.
      pg.querySelector('.page-content')?.getAnimations().forEach((a) => a.finish())
      pg.scrollTop = 0
      if (!prev) return
      flying.current = true
      prev.classList.add('sec-leaving')
      prev.inert = true
      prev.style.top = `${-top}px`
      pg.append(prev)
      // The copy's nodes restart their CSS animations: its content's entrance fade (page.css) would make it blink and shift.
      // Only the finite ones end here; the looping header glyphs get their times back below.
      for (const a of prev.getAnimations({ subtree: true })) if (a.effect?.getComputedTiming().endTime !== Infinity) a.finish()
      art(prev).forEach((el, n) => el.getAnimations().forEach((a, k) => (a.currentTime = times[n]?.[k] ?? a.currentTime)))
      // Ease in and out: the page starts moving gently and settles without a jolt.
      const slide: KeyframeAnimationOptions = { duration: 800, easing: 'cubic-bezier(.65,0,.35,1)' }
      // The header stays and cross-fades to the new one; only the content below it moves. Each body stays in place and
      // clips its sliding background and content at its own top (.sliding, page.css), so they never pass over the header.
      const live = pg.querySelector<HTMLElement>('.sec:not(.sec-leaving)')!
      const liveMain = live.querySelector<HTMLElement>('.page-main')!
      const H = innerHeight
      // The incoming background slides with its content; the outgoing one stays put under the incoming one, so no strip of
      // bare backdrop opens between the two while the old content drifts away.
      const move = (sec: HTMLElement, from: number, to: number, o: KeyframeAnimationOptions, background: boolean): Animation[] => {
        const main = sec.querySelector<HTMLElement>('.page-main')!
        main.classList.add('sliding')
        const frames = [from, to].map((y) => ({ transform: y ? `translateY(${y}px)` : 'none' }))
        const content = main.querySelector<HTMLElement>('.page-content')
        return [
          ...(background ? [main.animate(frames, { ...o, pseudoElement: '::before' })] : []),
          ...(content ? [content.animate(frames, o)] : []),
        ]
      }
      // Transparent while the content slides, so the old section shows behind the incoming header and above the incoming content.
      live.style.background = 'transparent'
      const anims = [
        ...move(live, dir * H, 0, slide, true),
        live.querySelector<HTMLElement>('.hero')!.animate([{ opacity: 0 }, { opacity: 1 }], slide),
        // Header text does not overlap: the old title and figures fade out in the first part, the new ones in after it.
        live.querySelector<HTMLElement>('.hero-body')!.animate([{ opacity: 0 }, { opacity: 0, offset: 0.45 }, { opacity: 1 }], slide),
        prev.querySelector<HTMLElement>('.hero-body')!.animate([{ opacity: 1 }, { opacity: 0, offset: 0.4 }, { opacity: 0 }], { ...slide, fill: 'forwards' }),
        ...move(prev, 0, -dir * 0.3 * H, { ...slide, fill: 'forwards' }, false),
      ]
      switching.current = () => anims.forEach((a) => a.updatePlaybackRate(3))
      await finished(anims)
      switching.current = null
      anims.forEach((a) => a.cancel())
      liveMain.classList.remove('sliding')
      live.style.background = ''
      prev.remove()
      finishTransition()
    },
    [flyIn, finishTransition],
  )

  /** Open from the board or switch tabs in place, keeping one Back step to the board. */
  const goTo = useCallback(async function goTo(j: number, onArrival?: () => void): Promise<void> {
    if (!cards.current[j]) return
    if (flying.current) {
      pendingTab.current = (): void => { void goTo(j, onArrival) }
      switching.current?.()
      return
    }
    const i = openRef.current
    if (i == null) {
      history.pushState({ p: SECTIONS[j].id }, '', `#p=${SECTIONS[j].id}`)
      await flyIn(j)
    } else if (i !== j) {
      await switchSection(i, j)
    }
    if (openRef.current === j && !flying.current) onArrival?.()
  }, [flyIn, switchSection])

  /** Route section links through the same transition as the cards and tabs. */
  function navigate(id: BriefSection, onArrival?: () => void): void {
    void goTo(SECTIONS.findIndex(section => section.id === id), onArrival)
  }

  // Phone swipe back: a mostly horizontal rightward swipe on an open section returns to the board.
  const swipe = useRef<{ x: number; y: number } | null>(null)
  const swipeStart = (e: TouchEvent<HTMLDivElement>): void => {
    const t = e.touches[0]
    swipe.current = innerWidth < SPLIT_WIDTH && e.touches.length === 1 ? { x: t.clientX, y: t.clientY } : null
  }
  const swipeEnd = (e: TouchEvent<HTMLDivElement>): void => {
    const from = swipe.current
    swipe.current = null
    const t = e.changedTouches[0]
    if (from && t.clientX - from.x > 80 && Math.abs(t.clientY - from.y) * 2 < t.clientX - from.x) back()
  }

  const back = useCallback(() => {
    if (flying.current) return
    if (history.state?.p) history.back()
    else {
      history.replaceState(null, '', location.pathname)
      flyOut()
    }
  }, [flyOut])

  // The phone's input is inert until the card has closed. Keep the deck at its current scroll position for the return flight.
  const focusLink = useRef(false)
  /** Return from a preview through normal board history, without submitting the link. */
  function addLink(): void {
    if (flying.current) {
      pendingTab.current = addLink
      return
    }
    focusLink.current = true
    back()
  }
  useLayoutEffect((): void => {
    if (open !== null || !focusLink.current) return
    focusLink.current = false
    board.current?.scrollTo({ top: 0 })
    board.current?.querySelector<HTMLInputElement>('.ask input[type="url"]')?.focus({ preventScroll: true })
  }, [open])

  // A phone-wide tab strip scrolls: centre the open section's tab so it is never cut off at the edge.
  useLayoutEffect(() => {
    const tab = document.querySelector<HTMLElement>('.sec-tabs [aria-current="page"]')
    const strip = tab?.parentElement
    if (tab && strip) strip.scrollLeft = tab.offsetLeft - strip.offsetLeft - (strip.clientWidth - tab.offsetWidth) / 2
  }, [open])

  useEffect(() => {
    if (!ready && (hasBrief || (release?.projectId && !project.error && !project.project))) return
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
      const { side: from, panel: p0 } = G
      const [to, p1] = sidebarWidths()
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
  }, [flyIn, flyOut, back, ready, hasBrief, release?.projectId, project.error, !!project.project])

  const r0 = reveal(g, 0)
  const landscapePreview = preview && g.vw >= 740 && g.vh < 540
  const columns = landscapePreview ? 5 : preview && g.vw >= 600 ? 3 : 2
  const vars = {
    '--cardW': `${CARD_W}px`,
    '--cardH': `${g.cardH}px`,
    '--pageLeft': `${g.pageLeft}px`,
    '--vh': `${g.vh}px`,
    '--miniW': `${g.miniW}px`,
    '--miniH': `${g.miniH}px`,
    '--sx0': r0.sx,
    '--sy0': r0.sy,
    '--pgx0': g.k / r0.sx,
    '--pgy0': g.k / r0.sy,
    '--r0': r0.radius,
    '--ck': 1 / g.k,
    // Fit the compact grid between 14px side margins with an 8px gap (responsive.css).
    '--mk': (g.vw - 28 - (columns - 1) * 8) / columns / CARD_W,
    '--askW': `${g.ask[0]}px`,
    '--askH': `${g.ask[1]}px`,
    '--askQ': g.askQ,
    '--chatPad': `${g.pad}px`,
    // On-screen zoom of the release block: its paddings divide by it to match the panel's (brief.css).
    '--chatZ': g.askQ * g.overview.s,
  } as CSSProperties

  return (
    <div className={ready ? 'app has-brief' : 'app'} style={vars}>
      <div className="viewport" inert={open !== null && g.pageLeft === 0}>
        <Feed />
        <div className="far" ref={far} />
        <div className="tint" ref={tint} />
        <div className="board" ref={board} data-screen={onCards ? 'cards' : 'chat'} onScroll={e => setOnCards(e.currentTarget.scrollTop > e.currentTarget.clientHeight / 3)}>
          <AskBox
            release={release}
            project={project}
            chat={chat}
            brief={brief}
            preview={preview}
            section={open != null ? SECTIONS[open].id : null}
            onCreate={create}
            onSkipBrief={ready ? undefined : skipBrief}
            onPlan={(): void => navigate('plan', (): void => setFocusPlan(true))}
            onTalk={talk}
          />
          {/* Connectors share the board's overview, never the deck's temporary zoom. */}
          <div className="grid" />
          {ready && (
            <svg className="links" width="1" height="1" aria-hidden>
              {g.centers.map(([cx, cy], i) => (
                <path key={i} d={linkPath(cx, cy)} pathLength={1} />
              ))}
            </svg>
          )}
          <div className="deck" ref={deck} data-columns={columns} inert={open !== null}>
            {preview && <p className="preview-intro">
              <strong>Board preview</strong>
              Open a card for a quick guide. {canAddLink ? 'Add a link in Chat to create your brief.' : 'Start a new project to create a brief.'}
            </p>}
            {ready && SECTIONS.map((s, i) => <Card key={s.id} sec={s} i={i} g={g} data={project.project} brief={brief} preview={preview} onOpen={goTo} setRef={setRef} />)}
          </div>
        </div>
      </div>
      <div className="page" ref={page} tabIndex={-1} onTouchStart={swipeStart} onTouchEnd={swipeEnd} role="region" aria-label={open != null ? SECTIONS[open].title : undefined}>
        {open != null && <SectionPage sec={SECTIONS[open]} landed={landed} navigate={navigate} project={project} brief={brief} projectId={release?.projectId}
          preview={preview} onAddLink={canAddLink ? addLink : undefined}
          onPlanFocused={focusPlan ? (): void => setFocusPlan(false) : undefined} />}
      </div>
      {/* Back button and section tabs over the open page column; mounted when a section opens, so they come in during the flight (page.css). */}
      {open != null && (
        <div className="sec-bar">
          <button type="button" className="sec-tab sec-back" onClick={back}>
            <ArrowLeft size={15} /> Board
          </button>
          <nav className="sec-tabs" aria-label="Sections">
            {SECTIONS.map((s, i) => (
              <button
                key={s.id}
                type="button"
                className="sec-tab"
                style={{ '--i': i } as CSSProperties}
                aria-current={i === open ? 'page' : undefined}
                onClick={() => i !== open && goTo(i)}
              >
                {s.title}
              </button>
            ))}
          </nav>
        </div>
      )}
      {ready && (
        // Phone header, above an open section too (neither tab current there): either tab returns to the board, Chat at its top.
        <nav className="phone-tabs" aria-label="Screens">
          <button
            type="button"
            className="sec-tab"
            aria-current={open == null && !onCards ? 'page' : undefined}
            onClick={() => {
              board.current?.scrollTo({ top: 0, behavior: open == null ? 'smooth' : 'auto' })
              if (open != null) back()
            }}
          >
            Chat
          </button>
          <button
            type="button"
            className="sec-tab"
            aria-current={open == null && onCards ? 'page' : undefined}
            onClick={() => (open != null ? back() : deck.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }))}
          >
            Board
          </button>
        </nav>
      )}
    </div>
  )
}
