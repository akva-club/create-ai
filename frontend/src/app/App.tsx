import { useState } from 'react'
import Board from '../board/Board'
import { AccountSession } from '../sessions/AccountSession'
import Sidebar from './Sidebar'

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
      <AccountSession>
        <Sidebar onGo={go} />
        <Board key={run} />
      </AccountSession>
    </>
  )
}
