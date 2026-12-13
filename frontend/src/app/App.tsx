import { useState, useSyncExternalStore, type ReactNode } from 'react'
import { getApiClient } from '../api/client'
import Board from '../board/Board'
import { AccountSession } from '../sessions/AccountSession'
import Sidebar from './Sidebar'

/** Stay above the board and its sliding panels while model requests are in flight. */
function AiProgress(): ReactNode {
  const { ai } = getApiClient()
  const active = useSyncExternalStore(ai.subscribe, ai.active)
  return active && <div className="request-line ai-progress" role="progressbar" aria-label="AI is working" />
}

export default function App() {

  const [run, setRun] = useState(0)
  const go = (f: () => void) => {
    f()
    history.replaceState(null, '', location.pathname)
    document.body.classList.remove('flying')
    setRun((r) => r + 1)
  }
  return (
    <>
      <AiProgress />
      <AccountSession>
        <Sidebar onGo={go} />
        <Board key={run} />
      </AccountSession>
    </>
  )
}
