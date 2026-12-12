import { useSyncExternalStore } from 'react'

/** Стан входу: undefined — ще читаємо GET /api/session/, null — не авторизований, рядок — email/username. */
let user: string | null | undefined
const subs = new Set<() => void>()

export function setUser(u: string | null) {
  user = u
  subs.forEach((f) => f())
}

export const useUser = () =>
  useSyncExternalStore(
    (f) => (subs.add(f), () => void subs.delete(f)),
    () => user,
  )

// GET /api/session/ заодно ставить csrftoken cookie для POST входу. Backend недоступний — вважаємо, що не авторизований.
export const loadSession = () =>
  fetch('/api/session/', { credentials: 'same-origin' })
    .then((r) => r.json())
    .then((b) => setUser(b?.authenticated ? b.username : null))
    .catch(() => setUser(null))
