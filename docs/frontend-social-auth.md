# Frontend specification: Google and Apple authentication

## Scope and delivery boundary

Keep the release board public and offer one social authentication flow in its account menu. Google
and Apple each perform both registration and login: the first successful verified
provider identity creates an account; subsequent logins restore that identity's
account. There is no separate registration form.

The implementation is in `frontend/src/sessions/AccountSession.tsx`. It replaces both
the credential screen and the former Google Identity Services token integration.
The frontend consumes the shared session contract, submits server-owned OAuth
forms, and restores account state only from confirmed API responses. The board
remains visible during session loading, provider errors, and anonymous use. There
is no standalone login page or full-screen authentication gate.

## Deployment configuration

Local frontend and API origins use the same hostname and scheme so their Django
cookies can be shared by browser requests. Ports may differ locally. Use
`http://127.0.0.1:5173` and `http://127.0.0.1:8000` consistently; do not mix `localhost`
and `127.0.0.1`. Production uses HTTPS with `/api/` routed to Django from the
frontend origin. A separate canonical backend authentication subdomain requires
`AUTH_COOKIE_DOMAIN` set to the shared, operator-owned parent domain. Both hosts
must be within that domain, and all its subdomains must be trusted. Cookies retain
HttpOnly session protection and SameSite=Lax; provider form navigation uses the
backend origin while API calls use the frontend proxy. A local HTTPS reverse
proxy or tunnel on one registered domain is required to exercise Apple locally.

Keep Google client secrets and the Apple signing key on the server. No Google or
Apple frontend SDK, client-side token exchange, or token storage is required.

The session API publishes the canonical backend origin as `authOrigin`, derived
from `AUTH_BACKEND_ORIGIN`. Provider forms use that origin directly. There is no
separate frontend OAuth client ID or provider secret configuration. The server
rejects an origin mismatch rather than changing the provider callback.

## Session contract

The authoritative types are in `contracts/types/sessions.ts`.

`GET /api/session/` returns HTTP 200, sets a readable `csrftoken` cookie, and uses
`Cache-Control: private,no-store`:

```json
{
  "authenticated": false,
  "user": null,
  "providers": { "google": false, "apple": false },
  "authOrigin": "http://127.0.0.1:8000"
}
```

An authenticated response contains:

```json
{
  "authenticated": true,
  "user": { "id": "42", "email": "person@example.com", "displayName": "Person" },
  "providers": { "google": true, "apple": true },
  "authOrigin": "http://127.0.0.1:8000"
}
```

Provider booleans indicate complete server configuration, not a successful live
provider connectivity test. Apple is unavailable without public HTTPS origins.
An empty display name is valid; use the email for the visible account label when
no name was supplied. Apple may provide an email relay address. Treat it as valid.

Use the stable `user.id` for account-scoped browser state, saved drafts, and storage
keys. Never derive account identity from display name or email. Clear account state
on logout and before switching users. Re-read the session after a 401 or GraphQL
`AUTH_REQUIRED`. If authentication expires, switch to guest drafts and offer sign-in
in the account menu while keeping the board visible. Guest and account drafts use
separate storage scopes; never silently transfer drafts between identities.

## Login and registration interaction

1. Render the board immediately and fetch the session with cookies included.
   Session loading or connection errors belong in the account menu and never block
   release intake or local drafts.
2. Show an account label and logout when authenticated. Otherwise provide a compact
   `Sign in` control that opens a nonmodal menu containing `Continue with Google`
   and `Continue with Apple`. Explain that continuing signs in or creates an account.
   Do not add a separate login page, password form, or mandatory authentication overlay.
3. Enable only configured providers. An unavailable provider must show an explicit
   configuration message; do not simulate success or switch providers automatically.
4. On selection, submit a normal top-level HTML form using POST to the canonical
   backend origin plus `/api/session/google/` or `/api/session/apple/`. Include the
   latest cookie token in the `csrfmiddlewaretoken` form field. Use the actual form
   navigation, not `fetch` following a cross-origin redirect. Disable duplicate
   submissions. The form accepts no `next`, `callback_url`, `process`, scope, or
   user-supplied redirect parameters.
5. The backend returns 302 to the selected provider. The provider returns to the
   backend callback, which exchanges and validates the authorization response and
   establishes a Django HttpOnly session cookie. The browser then returns to the
   fixed frontend URL `<AUTH_FRONTEND_ORIGIN>/auth/callback`.
6. Implement that frontend route, inspect its allowlisted `error` query parameter,
   then fetch `GET /api/session/` again. A callback URL alone is never evidence of
   authentication. Use the newly rotated CSRF cookie for later writes.
7. Clear callback query parameters and restore the confirmed account scope. On failure,
   keep the board visible, open the account menu with the corresponding English error,
   and allow an intentional retry. Never render provider query parameters as HTML.

The application owns the final internal route after success. Do not forward
arbitrary return URLs to the backend or expose authorization codes in UI, analytics,
logs, browser storage, or application state.

## Logout

Send `DELETE /api/session/` with cookies and `X-CSRFToken` from the current cookie.
A successful response has `authenticated: false` and `user: null`. Clear account
state after confirmed logout. Show an error if logout fails instead of pretending
it succeeded. Logging out of this application does not sign out of Google or Apple.

## Error handling

Direct API errors use `{ "code": "...", "message": "..." }`.

| Status/code | Frontend behavior |
| --- | --- |
| 503 `AUTH_NOT_CONFIGURED` | Explain that the selected provider is unavailable; allow another configured button |
| 400 `AUTH_ORIGIN_MISMATCH` | Report a deployment configuration error; do not retry another origin |
| 400 `VALIDATION_ERROR` | Report an invalid login request; correct the client contract |
| 403 `CSRF_FAILED` | Refresh the session/token and let the user intentionally retry |
| 409 `ALREADY_AUTHENTICATED` | Refresh the session and enter the current account |
| 405 `METHOD_NOT_ALLOWED` | Correct the HTTP method; password login is removed |

Provider callbacks return to `/auth/callback` with a finite set of error values.

| Callback error | English UI message |
| --- | --- |
| `cancelled` | Sign-in was cancelled. |
| `verified_email_required` | A verified email from the selected provider is required. |
| `account_conflict` | Sign in with the provider originally used for this account. |
| `account_inactive` | This account is inactive. |
| `account_linking_disabled` | Connecting another provider is not supported. |
| `unsupported_provider` | This authentication provider is not supported. |
| `unknown`, `permission_denied`, `signup_closed`, or another value | Sign-in could not be completed. Please try again. |

Do not auto-link Google and Apple identities based on matching emails. Existing
password accounts cannot sign in using their previous credentials. Ownership is
preserved; transferring an existing account to a provider requires a separately
reviewed migration with verified ownership, not a frontend recovery flow.

## Acceptance criteria

- The board opens immediately without a login page or mandatory authentication overlay.
- The account menu offers only Google and Apple for first-time and returning users.
- Real Google authorization creates one passwordless account and returns to the app.
- A second real Google login restores the same account and its projects.
- Real Apple authorization works through a registered HTTPS domain, including the
  form POST callback, email relay addresses, and later logins without a display name.
- Cancelling or denying consent creates no account and displays a recoverable error.
- Invalid, expired, replayed, and foreign-browser state cannot authenticate a session.
- Another identity cannot access projects owned by the first account.
- Reload, session expiry, logout, CSRF rotation, and account-scoped drafts work.
- Removed username/password callers and imports no longer exist in frontend source.
- TypeScript build and real browser checks pass against the configured Docker API.

Regression tests that substitute an upstream provider response do not count as real
Google or Apple acceptance. Live acceptance requires configured provider credentials
and actual user consent; no production account or provider session is fabricated.
