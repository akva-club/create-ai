import { useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore, type MouseEvent, type PointerEvent as ReactPointerEvent, type ReactNode } from 'react'
import logo from './assets/logo.svg'
import { Archive, ArchiveRestore, ChevronRight, Ellipsis, FolderInput, FolderPlus, PanelLeftClose, PanelLeftOpen, Pencil, SquarePen, Trash2 } from 'lucide-react'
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
  signedIn,
  started,
  subscribe,
  type ChatItem,
  type Section,
} from '../sessions/persist'
import { getApiClient } from '../api/client'
import { DomainError } from '../api/errors'
import CreditsUsage from '../integrations/CreditsUsage'
import VideoProgressPanel from '../videos/VideoProgressPanel'

const WIDE = '(min-width: 1100px)'
const SIDE_KEY = 'akva:side'
const WIDTH_KEY = 'akva:side-width'
// Range the user can drag the panel width in (--sideW, app/sidebar.css).
const MIN_WIDTH = 180
const MAX_WIDTH = 360
const fitWidth = (w: number): number => Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, Math.round(w)))

/** Read the reserved and visible widths even before the stylesheets load. A drawer overlays the board. */
export function sidebarWidths(): [reserved: number, visible: number] {
  const root = document.documentElement
  const width = matchMedia(WIDE).matches ? parseFloat(root.style.getPropertyValue('--sideW')) : 0
  return [width, root.classList.contains('side-on') ? width : 0]
}

/** Sidebar: new release and release history. A separate component, so list updates do not re-render the board. */
export default function Sidebar({ onGo }: { onGo(f: () => void): void }) {
  useSyncExternalStore(subscribe, getVersion)
  // Wide window: the panel sits at the side and its collapsed state is remembered. Narrow window: a drawer over the board, closed at first.
  // First launch without releases: closed until the user opens it.
  const [open, setOpen] = useState(() => {
    const saved = localStorage.getItem(SIDE_KEY)
    return matchMedia(WIDE).matches && saved !== 'closed' && (saved === 'open' || chats().length > 0)
  })
  useEffect(() => {
    const wide = matchMedia(WIDE)
    /** A desktop panel must not cover the brief when the viewport becomes narrow. */
    function resize(): void {
      setOpen(wide.matches && localStorage.getItem(SIDE_KEY) !== 'closed')
    }
    wide.addEventListener('change', resize)
    return (): void => wide.removeEventListener('change', resize)
  }, [])
  const all = chats()
  const list = all.filter((c) => !c.archived)
  const archived = all.filter((c) => c.archived)
  const secs = sections()
  const [menu, setMenu] = useState<MenuAt | null>(null)
  const on = open
  // The board reads both the visibility and width on its first render.
  document.documentElement.classList.toggle('side-on', on)
  const [width, setWidth] = useState(() => {
    const saved = Number(localStorage.getItem(WIDTH_KEY))
    return saved > 0 ? fitWidth(saved) : 220
  })
  // Set during render like the class above, so the board's first fit already uses this width.
  document.documentElement.style.setProperty('--sideW', `${width}px`)
  // The panel appeared, hid or changed width: the board recomputes its fit (resize handler in Board.tsx).
  useLayoutEffect(() => void dispatchEvent(new Event('resize')), [on, width])
  /** Drag the panel's right edge: the width follows the pointer within the range and is remembered on release. */
  const startResize = (e: ReactPointerEvent<HTMLDivElement>) => {
    const handle = e.currentTarget
    handle.setPointerCapture(e.pointerId)
    document.documentElement.classList.add('side-resizing')
    let last = width
    const move = (ev: PointerEvent) => setWidth((last = fitWidth(ev.clientX)))
    const up = () => {
      handle.removeEventListener('pointermove', move)
      document.documentElement.classList.remove('side-resizing')
      localStorage.setItem(WIDTH_KEY, String(last))
    }
    handle.addEventListener('pointermove', move)
    handle.addEventListener('pointerup', up, { once: true })
    handle.addEventListener('pointercancel', up, { once: true })
  }
  const toggle = (v: boolean) => {
    setOpen(v)
    if (matchMedia(WIDE).matches) localStorage.setItem(SIDE_KEY, v ? 'open' : 'closed')
  }
  const go = (f: () => void) => {
    if (!matchMedia(WIDE).matches) setOpen(false)
    onGo(f)
  }
  // The chat is already open: no reload and no opening animation, only the conversation scrolls to its latest message.
  const toBottom = () => {
    if (!matchMedia(WIDE).matches) setOpen(false)
    const log = document.querySelector('.release-log')
    log?.scrollTo({ top: log.scrollHeight, behavior: 'smooth' })
  }
  // ⋯ opens the menu under the button; right click opens it under the cursor.
  const openMenu = (e: MouseEvent, at: Omit<MenuAt, 'x' | 'y'>) => {
    e.preventDefault()
    const r = e.currentTarget.getBoundingClientRect()
    const btn = e.type === 'click'
    setMenu({ ...at, x: btn ? r.left : e.clientX, y: btn ? r.bottom + 4 : e.clientY })
  }
  const row = (c: ChatItem) => (
    <li key={c.id} className="side-row" onContextMenu={(e) => openMenu(e, { chat: c })}>
      <button type="button" className="side-item" title={c.title} aria-current={c.active || undefined} onClick={() => (c.active ? toBottom() : go(() => openChat(c.id)))}>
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
      {/* One button for both states: it slides with the panel between the panel header and the window corner. */}
      <button type="button" className="btn-ghost side-toggle" aria-label={open ? 'Close sidebar' : 'Open sidebar'} aria-expanded={open} onClick={() => toggle(!open)}>
        {open ? <PanelLeftClose size={18} /> : <PanelLeftOpen size={18} />}
      </button>
      {/* Narrow screens: the open drawer covers the board; a tap beside it closes it (CSS shows the scrim below 1100 px only). */}
      {open && <div className="side-scrim" aria-hidden onClick={() => toggle(false)} />}
      <div className="side-resize" role="separator" aria-orientation="vertical" aria-label="Resize sidebar" onPointerDown={startResize} />
      <aside className="side" aria-label="Projects">
        <div className="side-brand">
          <img className="logo" src={logo} alt="GO TO TRENDS" />
        </div>
        <button type="button" className="side-item side-new" aria-current={!started(load()) || undefined} onClick={() => go(newChat)}>
          <SquarePen size={16} /> New project
        </button>
        <div className="side-scroll">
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
              <p className="side-h">Projects</p>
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
        </div>
        {/* Credits are an account read: a guest request would fail and restart the session check. */}
        {signedIn() && <VideoProgressPanel onOpen={(): void => { if (!matchMedia(WIDE).matches) setOpen(false) }} />}
        {signedIn() && <CreditsUsage />}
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
                onClick={async () => {
                  if (!confirm(`Delete "${c.title}"? This cannot be undone.`)) return
                  if (c.conversationId) {
                    try {
                      await getApiClient().deleteConversation(c.conversationId)
                    } catch (failure: unknown) {
                      // A conversation already deleted elsewhere is gone either way.
                      if (!(failure instanceof DomainError && failure.code === 'NOT_FOUND')) {
                        alert(failure instanceof Error ? failure.message : 'The conversation could not be deleted.')
                        return
                      }
                    }
                  }
                  // Deleting the open release remounts the board on another one.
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

interface MenuAt {
  x: number
  y: number
  chat?: ChatItem
  section?: Section
}

/** Sidebar context menu: closes on an outside click, Esc or scroll; focus returns to where it was opened from. */
function Menu({ at, onClose, children }: { at: MenuAt; onClose(): void; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const el = ref.current!
    // Keep it inside the window.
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
