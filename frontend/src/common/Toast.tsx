import { useEffect, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { CircleAlert, CircleCheck, Search, X } from 'lucide-react'

/** Mount above the transformed board so feedback stays centered in the viewport. */
export function Toast({ notice, leaving, dismiss, action, className }: {
  notice: { text: string; tone: 'ok' | 'info' | 'warn' | 'err' }
  className: string
  /** The toast is fading out after a dismissal (see `useExit`). */
  leaving: boolean
  dismiss(): void
  action?: { label: string; run(): void }
}): ReactNode {
  const hasAction = !!action
  const [paused, setPaused] = useState(false)
  useEffect(() => {
    if (paused) return
    const timer = window.setTimeout(dismiss, hasAction ? 4500 : 2800)
    return () => window.clearTimeout(timer)
  }, [notice.text, notice.tone, paused, dismiss, hasAction])
  const Icon = notice.tone === 'ok' ? CircleCheck : notice.tone === 'info' ? Search : CircleAlert
  return createPortal(<div className={`toast ${className}`} data-tone={notice.tone} data-leaving={leaving || undefined}
    onMouseEnter={() => setPaused(true)} onMouseLeave={() => setPaused(false)}
    onFocus={() => setPaused(true)} onBlur={() => setPaused(false)}>
    <Icon size={20} aria-hidden />
    <div>
      <div role="status">{notice.text}</div>
      {action && <button type="button" onClick={action.run}>{action.label}</button>}
    </div>
    <button type="button" aria-label="Dismiss notification" onClick={dismiss}><X size={16} aria-hidden /></button>
  </div>, document.body)
}
