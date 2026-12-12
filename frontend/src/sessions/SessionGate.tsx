import { Fragment, useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { getApiClient } from '../api/client'
import type { AuthProvider, SessionState } from '../api/types'
import { scopeToUser } from '../lib/persist'
import { callbackMessage, SESSION_EXPIRED_EVENT } from './contracts'

const PROVIDERS: readonly [AuthProvider, string][] = [['google', 'Google'], ['apple', 'Apple']]

/** Remove account-specific board state when the authoritative server session changes. */
function clearBoard(): void {
  scopeToUser(null)
  document.body.classList.remove('flying')
  document.documentElement.classList.remove('side-on')
}

/** Use one server-owned OAuth flow for signup, login, session restoration, and logout. */
export function SessionGate({ children }: { children: ReactNode }): ReactNode {
  const [api] = useState(getApiClient)
  const [session, setSession] = useState<SessionState | null>(null)
  const [error, setError] = useState(() => callbackMessage(location.href))
  const [connectionError, setConnectionError] = useState('')
  const [pendingProvider, setPendingProvider] = useState<AuthProvider | null>(null)
  const [signingOut, setSigningOut] = useState(false)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let active = true
    if (location.pathname === '/auth/callback') history.replaceState(null, '', '/')
    api.session().then((state) => {
      if (!active) return
      scopeToUser(state.user?.id ?? null)
      setSession(state)
      setConnectionError('')
    }).catch((failure: unknown) => {
      if (active) setConnectionError(failure instanceof Error ? failure.message : 'Session request failed.')
    })
    return () => { active = false }
  }, [api, attempt])

  useEffect(() => {
    /** Hide protected content until the server confirms the session again. */
    function refresh(): void {
      clearBoard()
      setSession(null)
      setConnectionError('')
      setPendingProvider(null)
      setAttempt((value) => value + 1)
    }
    /** Recheck authentication when the browser restores an earlier page from its cache. */
    function restored(event: PageTransitionEvent): void {
      if (event.persisted) refresh()
    }
    window.addEventListener(SESSION_EXPIRED_EVENT, refresh)
    window.addEventListener('pageshow', restored)
    return () => {
      window.removeEventListener(SESSION_EXPIRED_EVENT, refresh)
      window.removeEventListener('pageshow', restored)
    }
  }, [])

  /** Submit the latest CSRF token through a real top-level provider form navigation. */
  function signIn(event: FormEvent<HTMLFormElement>, provider: AuthProvider): void {
    const token = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]*)/)?.[1]
    if (!token || pendingProvider || !session?.providers[provider]) {
      event.preventDefault()
      setError('Sign-in could not start. Refresh the session and try again.')
      return
    }
    const field = event.currentTarget.elements.namedItem('csrfmiddlewaretoken') as HTMLInputElement
    field.value = decodeURIComponent(token)
    setError('')
    setPendingProvider(provider)
  }

  /** Clear account state only after the backend confirms that logout succeeded. */
  async function signOut(): Promise<void> {
    setSigningOut(true)
    setError('')
    try {
      const state = await api.logout()
      clearBoard()
      setSession(state)
    } catch (failure: unknown) {
      setError(failure instanceof Error ? failure.message : 'Sign out failed.')
    } finally {
      setSigningOut(false)
    }
  }

  if (!session) return <main className="account-screen"><div className="account-card">
    <h1>AKVA CLUB</h1>
    <p role={connectionError ? 'alert' : 'status'}>{connectionError || 'Connecting to your account…'}</p>
    {connectionError && <button className="btn-primary" onClick={() => {
      setConnectionError('')
      setAttempt((value) => value + 1)
    }}>Retry</button>}
  </div></main>

  if (!session.authenticated || !session.user) return <main className="account-screen"><div className="account-card">
    <h1>Welcome to AKVA CLUB</h1>
    <p>Continue with Google or Apple to sign in or create your account.</p>
    {PROVIDERS.map(([provider, name]) => <form key={provider} action={`${session.authOrigin}/api/session/${provider}/`} method="POST" onSubmit={(event) => signIn(event, provider)}>
      <input type="hidden" name="csrfmiddlewaretoken" />
      <button className="btn-primary account-provider" disabled={!session.providers[provider] || pendingProvider !== null} aria-describedby={!session.providers[provider] ? `${provider}-unavailable` : undefined}>
        {pendingProvider === provider ? `Connecting to ${name}…` : `Continue with ${name}`}
      </button>
      {!session.providers[provider] && <p id={`${provider}-unavailable`} className="account-unavailable">{name} sign-in is currently unavailable.</p>}
    </form>)}
    {error && <p role="alert" className="err">{error}</p>}
  </div></main>

  return <Fragment key={session.user.id}>
    <div className="account-menu"><span>{session.user.displayName || session.user.email}</span><button className="btn-ghost" disabled={signingOut} onClick={signOut}>Sign out</button>
      {error && <p role="alert">{error}</p>}
    </div>
    {children}
  </Fragment>
}
