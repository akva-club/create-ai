import { Fragment, useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { getApiClient } from '../api/client'
import type { SessionState } from '../api/types'
import { scopeToUser } from './persist'
import { syncConversations } from '../intake/conversations'
import { callbackMessage, SESSION_EXPIRED_EVENT } from './contracts'

/** Remove account-specific board state when the authoritative server session changes. */
function changeAccount(userId: string | null): void {
  if (!scopeToUser(userId)) return
  document.body.classList.remove('flying')
  document.documentElement.classList.remove('side-on')
}

/** Restore account scope and offer OAuth in a menu while keeping the board public. */
export function AccountSession({ children }: { children: ReactNode }): ReactNode {
  const [api] = useState(getApiClient)
  const [session, setSession] = useState<SessionState | null>(null)
  const [error, setError] = useState(() => callbackMessage(location.href))
  const [connectionError, setConnectionError] = useState('')
  const [signingIn, setSigningIn] = useState(false)
  const [signingOut, setSigningOut] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [menuOpen, setMenuOpen] = useState(() => !!callbackMessage(location.href))
  const menu = useRef<HTMLElement>(null)
  const menuButton = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    let active = true
    if (location.pathname === '/auth/callback') history.replaceState(null, '', '/')
    api.session().then(async (state) => {
      if (!active) return
      changeAccount(state.user?.id ?? null)
      // The board opens after the sync, so it shows the account's stored conversations.
      if (state.user) {
        try {
          await syncConversations(api)
        } catch (failure: unknown) {
          if (active) setError(`Conversations were not synced with your account. ${failure instanceof Error ? failure.message : 'The request failed.'}`)
        }
      }
      if (!active) return
      setSession(state)
      setConnectionError('')
    }).catch((failure: unknown) => {
      if (active) setConnectionError(failure instanceof Error ? failure.message : 'Session request failed.')
    })
    return () => { active = false }
  }, [api, attempt])

  useEffect(() => {
    /** Clear private drafts while checking the session, retaining the public board. */
    function refresh(): void {
      changeAccount(null)
      setSession(null)
      setConnectionError('')
      setSigningIn(false)
      setAttempt((value) => value + 1)
    }
    /** Record a rejected protected API action; the sign-in menu opens only on user request. */
    function expired(): void {
      refresh()
      setError('Sign in to save changes to your account.')
    }
    /** Recheck authentication when the browser restores an earlier page from its cache. */
    function restored(event: PageTransitionEvent): void {
      if (event.persisted) refresh()
    }
    window.addEventListener(SESSION_EXPIRED_EVENT, expired)
    window.addEventListener('pageshow', restored)
    return () => {
      window.removeEventListener(SESSION_EXPIRED_EVENT, expired)
      window.removeEventListener('pageshow', restored)
    }
  }, [])

  useEffect(() => {
    if (!menuOpen) return
    /** Dismiss the nonmodal account menu without interrupting board interactions. */
    function outside(event: PointerEvent): void {
      if (!menu.current?.contains(event.target as Node)) setMenuOpen(false)
    }
    /** Return keyboard focus to the account control when dismissing with Escape. */
    function escape(event: KeyboardEvent): void {
      if (event.key !== 'Escape') return
      setMenuOpen(false)
      menuButton.current?.focus()
    }
    window.addEventListener('pointerdown', outside)
    window.addEventListener('keydown', escape)
    return () => {
      window.removeEventListener('pointerdown', outside)
      window.removeEventListener('keydown', escape)
    }
  }, [menuOpen])

  /** Submit the latest CSRF token through a real top-level provider form navigation. */
  function signIn(event: FormEvent<HTMLFormElement>): void {
    const token = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]*)/)?.[1]
    if (!token || signingIn || !session?.providers.google) {
      event.preventDefault()
      setError('Sign-in could not start. Refresh the session and try again.')
      return
    }
    const field = event.currentTarget.elements.namedItem('csrfmiddlewaretoken') as HTMLInputElement
    field.value = decodeURIComponent(token)
    setError('')
    setSigningIn(true)
  }

  /** Clear account state only after the backend confirms that logout succeeded. */
  async function signOut(): Promise<void> {
    setSigningOut(true)
    setError('')
    try {
      const state = await api.logout()
      changeAccount(null)
      setSession(state)
    } catch (failure: unknown) {
      setError(failure instanceof Error ? failure.message : 'Sign out failed.')
    } finally {
      setSigningOut(false)
    }
  }

  return <>
    <Fragment key={session?.user?.id ?? 'guest'}>{children}</Fragment>
    <aside className="account-menu" aria-label="Account" ref={menu}>
      {session?.user ? <>
        <span>{session.user.displayName || session.user.email}</span>
        <button className="btn-ghost" disabled={signingOut} onClick={signOut}>Sign out</button>
        {error && <p role="alert">{error}</p>}
      </> : <>
        <button ref={menuButton} className="btn-ghost" aria-expanded={menuOpen} aria-controls="account-panel" onClick={() => setMenuOpen((value) => !value)}>Sign in</button>
        {menuOpen && <div id="account-panel" className="account-panel">
          {!session ? <>
            <p role={connectionError ? 'alert' : 'status'}>{connectionError || 'Checking your session…'}</p>
            {connectionError && <button className="btn-ghost" onClick={() => {
              setConnectionError('')
              setAttempt((value) => value + 1)
            }}>Retry</button>}
          </> : <>
            <p>Releases are kept in this browser. Sign in to search creators, run research and save releases to your account.</p>
            <form action={`${session.authOrigin}/api/session/google/`} method="POST" onSubmit={signIn}>
              <input type="hidden" name="csrfmiddlewaretoken" />
              <button className="btn-primary account-provider" disabled={!session.providers.google || signingIn} aria-describedby={!session.providers.google ? 'google-unavailable' : undefined}>
                {signingIn ? 'Connecting to Google…' : 'Continue with Google'}
              </button>
              {!session.providers.google && <p id="google-unavailable" className="account-unavailable">Google sign-in is currently unavailable.</p>}
            </form>
          </>}
          {error && <p role="alert" className="err">{error}</p>}
        </div>}
      </>}
    </aside>
  </>
}
