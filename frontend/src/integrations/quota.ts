import { useSyncExternalStore } from 'react'
import { getApiClient } from '../api/client'
import type { ProviderQuota } from '../api/types'

// One provider credit reading shared by every view that shows or refreshes it.
let current: ProviderQuota | null = null
const listeners = new Set<() => void>()

/** Subscribe a view to credit changes; returns the unsubscribe function. */
function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

/** Read the credits from the server ledger (no provider call); a failure leaves the last known value. */
export function refreshQuota(): Promise<void> {
  return getApiClient()
    .providerQuota()
    .then(
      (quota) => {
        current = quota
        listeners.forEach((l) => l())
      },
      () => undefined,
    )
}

/** The last credit reading, null until one succeeds. */
export function useQuota(): ProviderQuota | null {
  return useSyncExternalStore(subscribe, () => current)
}
