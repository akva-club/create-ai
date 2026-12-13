import { useState, useSyncExternalStore, type ReactNode } from 'react'
import { getApiClient } from '../api/client'
import Board from '../board/Board'
import { AccountSession } from '../sessions/AccountSession'
import Sidebar from './Sidebar'
import { chatOfProject, openChat } from '../sessions/persist'
import { VideoActivityProvider } from '../videos/VideoActivity'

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
  /** Switch to the matching release and open Video when its board mounts. */
  function openElsewhere(projectId: string): void {
    const chat = chatOfProject(projectId)
    if (!chat) return
    go(() => openChat(chat))
    history.replaceState(null, '', `${location.pathname}#p=video`)
  }
  return (
    <>
      <AiProgress />
      <AccountSession>
        <VideoActivityProvider openElsewhere={openElsewhere}>
          <Sidebar onGo={go} />
          <Board key={run} />
        </VideoActivityProvider>
      </AccountSession>
    </>
  )
}
