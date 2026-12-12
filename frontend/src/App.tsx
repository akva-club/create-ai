import { useLayoutEffect, useState, useSyncExternalStore } from 'react'
import { PanelLeftClose, PanelLeftOpen, SquarePen } from 'lucide-react'
import Board from './board/Board'
import { chats, getVersion, load, newChat, openChat, subscribe } from './lib/persist'

const WIDE = '(min-width: 1100px)'
const SIDE_KEY = 'akva:side'

/** Бічна панель: новий реліз і історія релізів. Окремий компонент — оновлення списку не перемальовує дошку. */
function Sidebar({ onGo }: { onGo(f: () => void): void }) {
  useSyncExternalStore(subscribe, getVersion)
  // Широке вікно: панель збоку, згорнута/розгорнута — запам'ятовуємо. Вузьке: шторка поверх дошки, спершу закрита.
  const [open, setOpen] = useState(() => matchMedia(WIDE).matches && localStorage.getItem(SIDE_KEY) !== 'closed')
  const list = chats()
  // Поки релізів немає, панелі немає зовсім.
  const on = list.length > 0 && open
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
  if (!list.length) return null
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
        <p className="side-h">Releases</p>
        <ul className="side-list">
          {list.map((c) => (
            <li key={c.id}>
              <button type="button" className="side-item" title={c.title} aria-current={c.active || undefined} onClick={() => go(() => openChat(c.id))}>
                {c.title}
              </button>
            </li>
          ))}
        </ul>
      </aside>
    </>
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
    </>
  )
}
