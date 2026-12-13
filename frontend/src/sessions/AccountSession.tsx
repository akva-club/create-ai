import { Fragment, useEffect, useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { getApiClient } from '../api/client'
import type { SessionState } from '../api/types'
import { load, scopeToUser } from './persist'
import { syncConversations } from '../intake/conversations'
import { callbackMessage, SESSION_EXPIRED_EVENT } from './contracts'

// The last confirmed account: the board opens with its saved drafts before the session check returns.
const LAST_ACCOUNT_KEY = 'akva:account'

/** Remove account-specific board state when the authoritative server session changes. */
function changeAccount(userId: string | null): void {
  if (!scopeToUser(userId)) return
  document.body.classList.remove('flying')
  document.documentElement.classList.remove('side-on')
}

/** Render the multicolor Google "G" mark for the sign-in button. */
function GoogleIcon(): ReactNode {
  return <svg width="18" height="18" viewBox="0 0 48 48" aria-hidden="true">
    <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
    <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
    <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
    <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
  </svg>
}

/** Restore account scope and start Google OAuth while keeping the board public. */
export function AccountSession({ children }: { children: ReactNode }): ReactNode {
  const [api] = useState(getApiClient)
  const [session, setSession] = useState<SessionState | null>(null)
  const [error, setError] = useState(() => callbackMessage(location.href))
  const [connectionError, setConnectionError] = useState('')
  const [signingIn, setSigningIn] = useState(false)
  const [signingOut, setSigningOut] = useState(false)
  const [attempt, setAttempt] = useState(0)
  // Drafts shown on the board: the last account at first, then whatever the server confirms.
  const [scope, setScope] = useState(() => {
    const saved = localStorage.getItem(LAST_ACCOUNT_KEY)
    changeAccount(saved)
    return saved
  })
  // Bumped when the sync replaced the open draft, so the board reopens on it.
  const [synced, setSynced] = useState(0)

  useEffect(() => {
    let active = true
    if (location.pathname === '/auth/callback') history.replaceState(null, '', '/')
    api.session().then(async (state) => {
      if (!active) return
      const userId = state.user?.id ?? null
      if (userId) localStorage.setItem(LAST_ACCOUNT_KEY, userId)
      else localStorage.removeItem(LAST_ACCOUNT_KEY)
      changeAccount(userId)
      setScope(userId)
      setSession(state)
      setConnectionError('')
      if (!state.user) return
      // The board is already open; the sync adds the account's stored conversations in the background.
      const open = load()
      try {
        await syncConversations(api)
      } catch (failure: unknown) {
        if (active) setError(`Conversations were not synced with your account. ${failure instanceof Error ? failure.message : 'The request failed.'}`)
      }
      if (active && load() !== open) setSynced((value) => value + 1)
    }).catch((failure: unknown) => {
      if (active) setConnectionError(failure instanceof Error ? failure.message : 'Session request failed.')
    })
    return () => { active = false }
  }, [api, attempt])

  useEffect(() => {
    /** Clear private drafts while checking the session, retaining the public board. */
    function refresh(): void {
      changeAccount(null)
      localStorage.removeItem(LAST_ACCOUNT_KEY)
      setScope(null)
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
      localStorage.removeItem(LAST_ACCOUNT_KEY)
      setScope(null)
      setSession(state)
    } catch (failure: unknown) {
      setError(failure instanceof Error ? failure.message : 'Sign out failed.')
    } finally {
      setSigningOut(false)
    }
  }

  const menu = useRef<HTMLElement>(null)
  // The sidebar keeps its list clear of this fixed menu, which grows upward with status and error lines.
  useLayoutEffect(() => {
    const observer = new ResizeObserver(([entry]) => {
      document.documentElement.style.setProperty('--account-h', `${Math.ceil(entry.borderBoxSize[0].blockSize)}px`)
    })
    observer.observe(menu.current!)
    return () => observer.disconnect()
  }, [])

  return <>
    <Fragment key={`${scope ?? 'guest'}:${synced}`}>{children}</Fragment>
    <aside ref={menu} className="account-menu" data-guest={scope === null || undefined} aria-label="Account">
      {session?.user ? <>
        <span>{session.user.displayName || session.user.email}</span>
        <button className="btn-ghost" disabled={signingOut} onClick={signOut}>Sign out</button>
        {error && <p role="alert">{error}</p>}
      </> : !session && !connectionError ? <span className="skeleton account-skeleton" role="status" aria-label="Checking your session" /> : <>
        <form action={session ? `${session.authOrigin}/api/session/google/` : undefined} method="POST" onSubmit={signIn}>
          <input type="hidden" name="csrfmiddlewaretoken" />
          <button className="btn-ghost account-provider" disabled={!session?.providers.google || signingIn} aria-describedby={session && !session.providers.google ? 'google-unavailable' : undefined}>
            <GoogleIcon />
            <span className="account-provider-label">{signingIn ? 'Connecting to Google…' : 'Sign in with Google'}</span>
          </button>
        </form>
        {connectionError && <>
          <p role="alert">{connectionError}</p>
          <button className="btn-ghost" onClick={() => {
            setConnectionError('')
            setAttempt((value) => value + 1)
          }}>Retry</button>
        </>}
        {session && !session.providers.google && <p id="google-unavailable">Google sign-in is currently unavailable.</p>}
        {error && <p role="alert">{error}</p>}
      </>}
    </aside>
  </>
}
