import { useSyncExternalStore } from 'react'
import { getApiClient } from '../api/client'
import { DomainError, errorText } from '../api/errors'
import type { ProviderQuota } from '../api/types'
import { notice, type Notice } from '../common/notices'

// One provider credit reading shared by every view that shows or refreshes it.
let current: ProviderQuota | null = null
let failure: Notice | null = null
const listeners = new Set<() => void>()

/** Subscribe a view to credit changes; returns the unsubscribe function. */
function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

/** Read the shared ledger balance and report an unavailable provider without stale data. */
export function refreshQuota(): Promise<void> {
  return getApiClient()
    .providerQuota()
    .then(
      (quota) => {
        current = quota
        failure = null
        listeners.forEach((l) => l())
      },
      (error: unknown) => {
        current = null
        const code = error instanceof DomainError ? error.code : 'CREDIT_CHECK_FAILED'
        failure = notice(code, { detail: errorText(error) })
        listeners.forEach((listener) => listener())
      },
    )
}

/** The last credit reading, null until one succeeds. */
export function useQuota(): ProviderQuota | null {
  return useSyncExternalStore(subscribe, () => current)
}

/** Expose the latest ledger failure to views that offer provider actions. */
export function useQuotaError(): Notice | null {
  return useSyncExternalStore(subscribe, () => failure)
}
