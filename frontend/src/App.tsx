import Board from './board/Board'

// shortcut: без login/store — спершу лише головний екран; сесію й StoreProvider підключимо з backend.
export default function App() {
  return (
    <>
      <header className="chrome">
        <div className="chrome-left">
          <span className="logo">A</span>
          <b>AKVA CLUB</b>
        </div>
      </header>
      <Board />
    </>
  )
}
