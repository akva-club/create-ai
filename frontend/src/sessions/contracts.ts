import { isJsonObject } from '../common/json.ts'
import { DomainError } from '../api/errors.ts'
import type { SessionState } from '../../../contracts/types/sessions.ts'

export const SESSION_EXPIRED_EVENT = 'akva:session-expired'

/** Validate the server-owned canonical origin before using it as a form destination. */
function authOrigin(value: unknown): value is string {
  if (typeof value !== 'string') return false
  let url: URL
  try {
    url = new URL(value)
  } catch {
    return false
  }
  return url.origin === value && !url.username && !url.password && (
    url.protocol === 'https:' ||
    url.protocol === 'http:' && ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname)
  )
}

/** Reject malformed authentication state instead of manufacturing an anonymous session. */
export function parseSessionState(value: unknown): SessionState {
  if (!isJsonObject(value) || typeof value.authenticated !== 'boolean' || !authOrigin(value.authOrigin) ||
    !isJsonObject(value.providers) || typeof value.providers.google !== 'boolean') {
    throw new DomainError('INVALID_RESPONSE', 'The server returned an invalid session.')
  }
  const { user, guestId, transferredGuestId } = value
  const validId = (id: unknown): id is string => typeof id === 'string' && /^[1-9]\d*$/.test(id)
  if ((guestId !== undefined && (value.authenticated || !validId(guestId))) ||
    (transferredGuestId !== undefined && (!value.authenticated || !validId(transferredGuestId)))) {
    throw new DomainError('INVALID_RESPONSE', 'The server returned an invalid guest workspace.')
  }
  if (value.authenticated ?
    !isJsonObject(user) || typeof user.id !== 'string' || !user.id || typeof user.email !== 'string' || typeof user.displayName !== 'string' :
    user !== null) {
    throw new DomainError('INVALID_RESPONSE', 'The server returned an invalid account identity.')
  }
  return {
    authenticated: value.authenticated,
    ...(guestId === undefined ? {} : { guestId }),
    ...(transferredGuestId === undefined ? {} : { transferredGuestId }),
    user: isJsonObject(user) ? { id: user.id as string, email: user.email as string, displayName: user.displayName as string } : null,
    providers: { google: value.providers.google },
    authOrigin: value.authOrigin,
  }
}

const CALLBACK_ERRORS: Readonly<Record<string, string>> = {
  cancelled: 'Sign-in was cancelled.',
  verified_email_required: 'A verified email from the selected provider is required.',
  account_conflict: 'Sign in with the provider originally used for this account.',
  account_inactive: 'This account is inactive.',
  account_linking_disabled: 'Connecting another provider is not supported.',
  unsupported_provider: 'This authentication provider is not supported.',
}

/** Translate only known callback codes; never display raw provider query parameters. */
export function callbackMessage(href: string): string {
  const url = new URL(href)
  if (url.pathname !== '/auth/callback' || !url.searchParams.has('error')) return ''
  const error = url.searchParams.get('error')!
  return Object.hasOwn(CALLBACK_ERRORS, error) ? CALLBACK_ERRORS[error] : 'Sign-in could not be completed. Please try again.'
}
