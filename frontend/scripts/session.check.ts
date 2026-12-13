import assert from 'node:assert/strict'
import { DomainError } from '../src/api/errors.ts'
import { callbackMessage, parseSessionState } from '../src/sessions/contracts.ts'

const anonymous = {
  authenticated: false,
  user: null,
  providers: { google: true },
  authOrigin: 'http://127.0.0.1:8000',
}
assert.deepEqual(parseSessionState(anonymous), anonymous)
const guest = { ...anonymous, guestId: '23' }
assert.deepEqual(parseSessionState(guest), guest)
const user = { id: '42', email: 'person@example.com', displayName: '' }
const transferred = { ...anonymous, authenticated: true, user, transferredGuestId: '23' }
assert.deepEqual(parseSessionState(transferred), transferred)
assert.deepEqual(parseSessionState({ ...anonymous, authenticated: true, user, internal: 'private' }), {
  ...anonymous, authenticated: true, user,
})
for (const value of [
  null, [], {},
  { ...anonymous, authenticated: true },
  { ...anonymous, user },
  { ...guest, authenticated: true, user },
  { ...guest, guestId: '' },
  { ...guest, guestId: 23 },
  { ...guest, guestId: '0' },
  { ...guest, transferredGuestId: '77' },
  { ...transferred, transferredGuestId: 'wrong' },
  { ...anonymous, authenticated: true, user: { ...user, id: '' } },
  { ...anonymous, providers: {} },
  { ...anonymous, providers: { google: 'true' } },
  { ...anonymous, authOrigin: 'javascript:alert(1)' },
  { ...anonymous, authOrigin: 'http://public.example.com' },
  { ...anonymous, authOrigin: 'https://example.com/api/session/' },
  { ...anonymous, authOrigin: 'https://user:secret@example.com' },
]) {
  assert.throws(() => parseSessionState(value), (error: unknown) => error instanceof DomainError && error.code === 'INVALID_RESPONSE')
}
assert.equal(callbackMessage('http://127.0.0.1:5173/auth/callback?error=cancelled'), 'Sign-in was cancelled.')
assert.equal(callbackMessage('http://127.0.0.1:5173/auth/callback?error=__proto__'), 'Sign-in could not be completed. Please try again.')
assert.equal(callbackMessage('http://127.0.0.1:5173/auth/callback?error=%3Cscript%3E'), 'Sign-in could not be completed. Please try again.')
assert.equal(callbackMessage('http://127.0.0.1:5173/auth/callback'), '')
assert.equal(callbackMessage('http://127.0.0.1:5173/?error=cancelled'), '')
console.log('session contract: ok')
