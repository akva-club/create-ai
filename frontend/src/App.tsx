import { useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore, type MouseEvent, type ReactNode } from 'react'
import { Archive, ArchiveRestore, ChevronRight, Ellipsis, FolderInput, FolderPlus, PanelLeftClose, PanelLeftOpen, Pencil, SquarePen, Trash2 } from 'lucide-react'
import Board from './board/Board'
import GoogleSignIn from './GoogleSignIn'
import { MockTag } from './ui'
import { useUser } from './lib/session'
import {
  addSection,
  chats,
  deleteChat,
  deleteSection,
  getVersion,
  load,
  moveToSection,
  newChat,
  openChat,
  renameSection,
  sections,
  setArchived,
  subscribe,
  type ChatItem,
  type Section,
} from './lib/persist'

const WIDE = '(min-width: 1100px)'
const SIDE_KEY = 'akva:side'

/** Бічна панель: новий реліз і історія релізів. Окремий компонент — оновлення списку не перемальовує дошку. */
function Sidebar({ onGo }: { onGo(f: () => void): void }) {
  useSyncExternalStore(subscribe, getVersion)
  // Широке вікно: панель збоку, згорнута/розгорнута — запам'ятовуємо. Вузьке: шторка поверх дошки, спершу закрита.
  const [open, setOpen] = useState(() => matchMedia(WIDE).matches && localStorage.getItem(SIDE_KEY) !== 'closed')
  const all = chats()
  const list = all.filter((c) => !c.archived)
  const archived = all.filter((c) => c.archived)
  const secs = sections()
  const user = useUser()
  const [menu, setMenu] = useState<MenuAt | null>(null)
  // Поки релізів немає (і в архіві теж), панелі немає зовсім.
  const on = all.length > 0 && open
  // Клас ставиться під час рендера: дошка (рендериться після панелі) вже в першому кадрі вписується з полем --side.
  document.documentElement.classList.toggle('side-on', on)
  // Панель з'явилась/сховалась — дошка перераховує вписування (обробник resize у Board.tsx).
  useLayoutEffect(() => void dispatchEvent(new Event('resize')), [on])
  const toggle = (v: boolean) => {
    setOpen(v)
    if (matchMedia(WIDE).matches) localStorage.setItem(SIDE_KEY, v ? 'open' : 'closed')
  }
  const go = (f: () => void) => {
    if (!matchMedia(WIDE).matches) setOpen(false)
    onGo(f)
  }
  // ⋯ — меню під кнопкою; правий клік — під курсором.
  const openMenu = (e: MouseEvent, at: Omit<MenuAt, 'x' | 'y'>) => {
    e.preventDefault()
    const r = e.currentTarget.getBoundingClientRect()
    const btn = e.type === 'click'
    setMenu({ ...at, x: btn ? r.left : e.clientX, y: btn ? r.bottom + 4 : e.clientY })
  }
  if (!all.length) return null
  const row = (c: ChatItem) => (
    <li key={c.id} className="side-row" onContextMenu={(e) => openMenu(e, { chat: c })}>
      <button type="button" className="side-item" title={c.title} aria-current={c.active || undefined} onClick={() => go(() => openChat(c.id))}>
        {c.title}
      </button>
      <button type="button" className="side-more" aria-label={`Options: ${c.title}`} aria-haspopup="menu" onClick={(e) => openMenu(e, { chat: c })}>
        <Ellipsis size={16} />
      </button>
    </li>
  )
  const close = () => setMenu(null)
  const c = menu?.chat
  const sec = menu?.section
  return (
    <>
      {!open && (
        <button type="button" className="btn-ghost side-toggle" aria-label="Open sidebar" onClick={() => toggle(true)}>
          <PanelLeftOpen size={18} />
        </button>
      )}
      <aside className="side" aria-label="Releases">
        <div className="side-brand">
          <span className="logo">A</span>
          <b>AKVA CLUB</b>
          <button type="button" className="btn-ghost side-close" aria-label="Close sidebar" onClick={() => toggle(false)}>
            <PanelLeftClose size={18} />
          </button>
        </div>
        <button type="button" className="side-item side-new" aria-current={!load().release || undefined} onClick={() => go(newChat)}>
          <SquarePen size={16} /> New release
        </button>
        {secs.map((s) => (
          <div key={s.id}>
            <div className="side-row side-sec" onContextMenu={(e) => openMenu(e, { section: s })}>
              <p className="side-h">{s.name}</p>
              <button type="button" className="side-more" aria-label={`Section options: ${s.name}`} aria-haspopup="menu" onClick={(e) => openMenu(e, { section: s })}>
                <Ellipsis size={16} />
              </button>
            </div>
            <ul className="side-list">{list.filter((x) => x.section === s.id).map(row)}</ul>
          </div>
        ))}
        {list.some((x) => !x.section) && (
          <>
            <p className="side-h">Releases</p>
            <ul className="side-list">{list.filter((x) => !x.section).map(row)}</ul>
          </>
        )}
        {archived.length > 0 && (
          <details className="side-arch">
            <summary className="side-h">
              <ChevronRight size={12} /> Archived ({archived.length})
            </summary>
            <ul className="side-list">{archived.map(row)}</ul>
          </details>
        )}
        {user && <Usage />}
      </aside>
      {menu && (
        <Menu at={menu} onClose={close}>
          {c && (
            <>
              <p className="menu-h">
                <FolderInput size={14} /> Move to section
              </p>
              {secs
                .filter((s) => s.id !== c.section)
                .map((s) => (
                  <Item key={s.id} sub onClick={() => moveToSection(c.id, s.id)}>
                    {s.name}
                  </Item>
                ))}
              {c.section && (
                <Item sub onClick={() => moveToSection(c.id, null)}>
                  No section
                </Item>
              )}
              <Item
                sub
                onClick={() => {
                  const name = prompt('Section name')?.trim()
                  if (name) moveToSection(c.id, addSection(name))
                }}
              >
                <FolderPlus size={14} /> New section…
              </Item>
              <hr />
              <Item onClick={() => setArchived(c.id, !c.archived)}>
                {c.archived ? <ArchiveRestore size={14} /> : <Archive size={14} />} {c.archived ? 'Unarchive' : 'Archive'}
              </Item>
              <Item
                danger
                onClick={() => {
                  if (!confirm(`Delete "${c.title}"? This cannot be undone.`)) return
                  // Видаляємо відкритий реліз — дошка перемонтовується на інший.
                  if (c.active) go(() => deleteChat(c.id))
                  else deleteChat(c.id)
                }}
              >
                <Trash2 size={14} /> Delete
              </Item>
            </>
          )}
          {sec && (
            <>
              <Item
                onClick={() => {
                  const name = prompt('Section name', sec.name)?.trim()
                  if (name) renameSection(sec.id, name)
                }}
              >
                <Pencil size={14} /> Rename
              </Item>
              <Item danger onClick={() => deleteSection(sec.id)}>
                <Trash2 size={14} /> Delete section
              </Item>
            </>
          )}
        </Menu>
      )}
    </>
  )
}

// shortcut: мок-витрати ІІ; коли backend рахуватиме токени — брати звідти.
const USAGE = [
  { name: '5-hour', reset: 'Resets at 2:00 PM', pct: 38 },
  { name: 'Weekly', reset: 'Resets Fri 2:00 AM', pct: 20 },
]

/** Витрати ІІ внизу бічної панелі. */
function Usage() {
  return (
    <section className="side-usage" aria-label="AI usage">
      <p className="side-h">
        AI usage <MockTag />
      </p>
      {USAGE.map((u) => (
        <div key={u.name} className="usage-row" title={u.reset}>
          <div className="usage-top">
            <span>{u.name}</span>
            <b>{u.pct}%</b>
          </div>
          <div className="usage-bar" role="progressbar" aria-label={`${u.name}, ${u.reset}`} aria-valuenow={u.pct} aria-valuemin={0} aria-valuemax={100}>
            <i style={{ width: `${u.pct}%` }} />
          </div>
        </div>
      ))}
    </section>
  )
}

interface MenuAt {
  x: number
  y: number
  chat?: ChatItem
  section?: Section
}

/** Контекстне меню панелі: закривається кліком поза ним, Esc, прокруткою; фокус повертається туди, звідки відкрили. */
function Menu({ at, onClose, children }: { at: MenuAt; onClose(): void; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const el = ref.current!
    // Не виходить за край вікна.
    el.style.left = `${Math.max(4, Math.min(at.x, innerWidth - el.offsetWidth - 4))}px`
    el.style.top = `${Math.max(4, Math.min(at.y, innerHeight - el.offsetHeight - 4))}px`
    const back = document.activeElement as HTMLElement | null
    el.querySelector('button')?.focus()
    return () => back?.focus()
  }, [at])
  useEffect(() => {
    const down = (e: PointerEvent) => !ref.current?.contains(e.target as Node) && onClose()
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
      if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return
      e.preventDefault()
      const items = [...ref.current!.querySelectorAll('button')]
      const i = items.indexOf(document.activeElement as HTMLButtonElement)
      items[(i + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length]?.focus()
    }
    addEventListener('pointerdown', down, true)
    addEventListener('keydown', key)
    addEventListener('resize', onClose)
    document.querySelector('.side')?.addEventListener('scroll', onClose)
    return () => {
      removeEventListener('pointerdown', down, true)
      removeEventListener('keydown', key)
      removeEventListener('resize', onClose)
      document.querySelector('.side')?.removeEventListener('scroll', onClose)
    }
  }, [onClose])
  return (
    <div ref={ref} className="menu" role="menu" onClick={(e) => (e.target as HTMLElement).closest('button') && onClose()}>
      {children}
    </div>
  )
}

function Item({ onClick, danger, sub, children }: { onClick(): void; danger?: boolean; sub?: boolean; children: ReactNode }) {
  return (
    <button type="button" role="menuitem" className={`menu-i${danger ? ' danger' : ''}${sub ? ' sub' : ''}`} onClick={onClick}>
      {children}
    </button>
  )
}

// shortcut: без login/store — спершу лише головний екран; сесію й StoreProvider підключимо з backend.
export default function App() {
  // Перемикання релізу: змінюємо поточну сесію й перемонтовуємо дошку з нуля (key).
  const [run, setRun] = useState(0)
  const go = (f: () => void) => {
    f()
    history.replaceState(null, '', location.pathname)
    document.body.classList.remove('flying')
    setRun((r) => r + 1)
  }
  return (
    <>
      <Sidebar onGo={go} />
      <Board key={run} />
      <GoogleSignIn />
    </>
  )
}
