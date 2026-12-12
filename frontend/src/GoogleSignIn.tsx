import { useEffect, useRef, useState } from 'react'
import { loadSession, setUser, useUser } from './lib/session'

// OAuth Web client ID; той самий, що GOOGLE_CLIENT_ID у backend .env. Порожній — кнопки немає.
const CLIENT_ID = import.meta.env.VITE_GOOGLE_CLIENT_ID as string | undefined

interface Gis {
  accounts: {
    id: {
      initialize(o: { client_id: string; callback(r: { credential: string }): void }): void
      renderButton(el: HTMLElement, o: Record<string, string>): void
    }
  }
}
declare global {
  interface Window {
    google?: Gis
  }
}

const csrf = () => decodeURIComponent(document.cookie.match(/(?:^|;\s*)csrftoken=([^;]*)/)?.[1] ?? '')

/** Заготовка входу через Google Identity Services: ID token → POST /api/auth/google/ → Django session. */
export default function GoogleSignIn() {
  const ref = useRef<HTMLDivElement>(null)
  const user = useUser()
  const [error, setError] = useState('')

  // Сесію читаємо до показу кнопки, щоб вхід переживав reload.
  useEffect(() => void loadSession(), [])

  useEffect(() => {
    if (!CLIENT_ID || user !== null) return
    const s = document.createElement('script')
    s.src = 'https://accounts.google.com/gsi/client'
    s.async = true
    s.onload = () => {
      window.google!.accounts.id.initialize({
        client_id: CLIENT_ID,
        callback: async ({ credential }) => {
          const res = await fetch('/api/auth/google/', {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf() },
            body: JSON.stringify({ credential }),
          })
          const body = await res.json().catch(() => null)
          if (res.ok && body?.authenticated) setUser(body.username)
          else setError(body?.message ?? `HTTP ${res.status}`)
        },
      })
      if (ref.current) window.google!.accounts.id.renderButton(ref.current, { theme: 'filled_black', size: 'medium' })
    }
    document.head.append(s)
    return () => s.remove()
  }, [user])

  if (user === undefined) return null
  return (
    <div className="google-signin">
      {user ? (
        <span>{user}</span>
      ) : CLIENT_ID ? (
        // Кнопку малює сам Google (GIS): власну кнопку він не приймає.
        <div ref={ref} />
      ) : (
        // shortcut: без VITE_GOOGLE_CLIENT_ID вхід неможливий — кнопка-заглушка; прибрати, коли client ID буде в усіх середовищах.
        <button type="button" className="btn-ghost google-btn" onClick={() => setError('Google sign-in is not configured.')}>
          Sign in with Google
        </button>
      )}
      {error && <p role="alert">{error}</p>}
    </div>
  )
}
