import { memo, useCallback, useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type PointerEvent } from 'react'
import { AskBox, type Release } from './AskBox'
import { Feed } from './Feed'
import { briefDone as savedDone, load, save } from '../lib/persist'
import { SECTIONS, SectionPage, type Section } from './sections'
import {
  CARD_H, CARD_W, EASE_UI, animateReveal, camTransform, cardEls, farTransform, finished, fitCam, flight, geometry,
  linkPath, linkPoint, measure, reveal, setOpenInline, type Cam, type Geo, type Poses, type Stage,
} from './engine'

const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches
// Ширина бічної панелі (--side у styles.css): дошка вписується з таким полем з обох боків.
const side = () => parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--side')) || 0

const Card = memo(function Card({ sec, i, g, onOpen, setRef }: { sec: Section; i: number; g: Geo; onOpen(i: number): void; setRef(i: number, el: HTMLDivElement | null): void }) {
  const [cx, cy] = g.centers[i]
  const tilt = (e: PointerEvent<HTMLDivElement>) => {
    if (document.body.classList.contains('flying')) return
    const r = e.currentTarget.getBoundingClientRect()
    const t = e.currentTarget.firstElementChild as HTMLElement
    const fx = (e.clientX - r.left) / r.width
    const fy = (e.clientY - r.top) / r.height
    t.style.setProperty('--tx', `${(fx - 0.5) * 12}deg`)
    t.style.setProperty('--ty', `${-(fy - 0.5) * 12}deg`)
    // Позиція відблиску в px картки (CARD_W×CARD_H).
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
      aria-label={`${sec.title}: ${sec.tiles.map(([k, v]) => `${k} ${v}`).join(', ')}`}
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
            <SectionPage sec={sec} index={i} mini />
          </div>
        </div>
        <div className="bedge" />
      </div>
    </div>
  )
})

export default function Board() {
  // Етап після перезавантаження — зі збереженої сесії; відновлений етап ставиться одразу, без анімацій появи.
  const [boot] = useState(() => {
    const s = load()
    const release: Release | null = s.release && { ...s.release, file: null, audioUrl: null }
    const ready = !!release && savedDone(s)
    return { release, ready, stage: (ready ? 'board' : release ? 'brief' : 'intake') as Stage }
  })
  const [release, setRelease] = useState<Release | null>(boot.release)
  const [g, setG] = useState(() => geometry(innerWidth, innerHeight, boot.stage, side()))
  // Картки з'являються лише після брифу; до того на дошці тільки центральний блок.
  const [ready, setReady] = useState(boot.ready)
  const [open, setOpen] = useState<number | null>(null)
  const [landed, setLanded] = useState(false)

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

  // Пози частин сторінки в картці: після кожного layout і після завантаження веб-шрифтів.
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

  // Камера: обзор, або (якщо розділ відкритий) знімок відкритого стану — доска «паркується» в обзорі.
  useLayoutEffect(() => {
    place(g.overview)
    const i = openRef.current
    const c = i != null && cards.current[i]
    if (c) setOpenInline(cardEls(c), g)
  }, [g])

  // Трек додано: камера плавно переходить від поля треку до блоку релізу (на низькому екрані масштаб менший).
  useLayoutEffect(() => {
    if (!release || release === boot.release || reduced()) return
    const G = gRef.current
    const a = geometry(G.vw, G.vh, 'intake', G.side).overview
    if (a.s === G.overview.s) return
    const o = { duration: 900, easing: EASE_UI }
    const anims = [
      board.current!.animate([{ transform: camTransform(G, a) }, { transform: camTransform(G, G.overview) }], o),
      far.current!.animate([{ transform: farTransform(G, a) }, { transform: farTransform(G, G.overview) }], o),
    ]
    return () => anims.forEach((x) => x.cancel())
  }, [release])

  const stage = useRef<Stage>(boot.stage)
  const create = useCallback((r: Release) => {
    save({ release: { title: r.title, url: r.url, cover: r.cover, source: r.source, artistHint: r.artistHint }, brief: null })
    stage.current = 'brief'
    setRelease(r)
    setG(geometry(innerWidth, innerHeight, 'brief', side()))
  }, [])
  const briefDone = useCallback(() => {
    stage.current = 'board'
    setReady(true)
    setG(geometry(innerWidth, innerHeight, 'board', side()))
  }, [])

  // Поява після брифу: камера плавно відходить від блоку релізу в обзор, лінії прорисовуються, картки підпливають
  // з останньої чверті своєї кривої. Поки поява йде, розділи не відкриваються (flying) — картки ще не на місці.
  // Layout-ефект: анімації стартують до першого кадру, інакше картки на мить видно на місці.
  useLayoutEffect(() => {
    if (!ready || boot.ready || reduced()) return
    const G = gRef.current
    const { cams } = flight(G, geometry(G.vw, G.vh, 'brief', G.side).overview, G.overview)
    const calm = 'cubic-bezier(.3,0,.15,1)' // нульова швидкість на старті, довге гальмування
    const anims: Animation[] = [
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

  /** snap — без польоту, одразу відкритий стан (пряме посилання #p= / перезавантаження). */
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
    el.classList.add('open') // над сусідами й зі скругленням через border-radius (styles.css)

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
    // Паркування: поки сторінка закриває доску, її transform — обзорний, а не ×1/k (інакше Chrome раструє ×5).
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
      // Жива сторінка їде поверх своєї мініатюри й гасне до 55% польоту.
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

  // URL: #p=<розділ>. Перед відкриттям у history кладемо запис дошки, щоб «Назад» вела на дошку.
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
    // #p= при завантаженні: розділ відкривається snap-ом, якщо дошка вже є (бриф завершено), інакше хеш прибираємо.
    // Пряме посилання без нашого запису в history — під ним кладемо запис дошки, щоб «Назад»/Esc вели на дошку.
    // openRef: StrictMode запускає ефект двічі, другий раз розділ уже відкритий.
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
      if (flying.current) return // свідоме спрощення: popstate під час польоту ігнорується
      const j = SECTIONS.findIndex((s) => s.id === history.state?.p)
      if (j >= 0 && openRef.current == null) flyIn(j)
      else if (j < 0 && openRef.current != null) flyOut()
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && openRef.current != null && !document.querySelector('dialog[open]')) back()
    }
    const onResize = () => setG(geometry(innerWidth, innerHeight, stage.current, side()))
    addEventListener('popstate', onPop)
    addEventListener('keydown', onKey)
    addEventListener('resize', onResize)
    return () => {
      removeEventListener('popstate', onPop)
      removeEventListener('keydown', onKey)
      removeEventListener('resize', onResize)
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
          <AskBox release={release} onCreate={create} onBriefDone={briefDone} />
          {ready && SECTIONS.map((s, i) => <Card key={s.id} sec={s} i={i} g={g} onOpen={openSection} setRef={setRef} />)}
        </div>
        <div className="vignette" />
      </div>
      <div className="page" ref={page} tabIndex={-1} role="region" aria-label={open != null ? SECTIONS[open].title : undefined}>
        {open != null && <SectionPage sec={SECTIONS[open]} index={open} landed={landed} onBack={back} />}
      </div>
    </div>
  )
}
