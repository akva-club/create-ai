# AKVA CLUB frontend

React, TypeScript, and Vite. Node 24 or newer is required.

```sh
npm --prefix frontend ci
npm --prefix frontend run dev
npm --prefix frontend run build
```

Vite serves `http://127.0.0.1:5173` and proxies `/api` to the actual Django service at
`http://127.0.0.1:8000`. Start the Docker API first and configure Google or Apple
using [the provider setup guide](../docs/social-auth-setup.md).

The public board opens immediately. Its account menu offers Google and Apple
server-side OAuth for both signup and login, without a separate authentication page. It submits a real form to the canonical `authOrigin` returned by the session
API and reads the confirmed session after the callback. Unconfigured providers are
explicitly unavailable. No password form, browser provider SDK, or token-login
endpoint is used. Credentials and provider tokens are never stored in localStorage.
The API client validates session responses, reads current CSRF cookies, and reports
transport or domain failures. Session loading and connection errors stay in the
account menu and never replace the board. An expired session switches to guest drafts
until the server confirms the current identity; protected server actions still
require authentication.

The release board keeps guest drafts separate from account-scoped browser drafts.
The home input sends tasks and supported source URLs to the actual Qwen-backed
intake endpoint. Responses and observed source fields remain in the current draft.
Source or model failures are shown explicitly; no model response is simulated. The guided brief
questionnaire is a deterministic form. Confirmed artist/title, audio upload, project
creation, and brief saving use actual API requests. A revision is marked saved and
board navigation is unlocked only after the backend acknowledges persistence.
Uploaded audio identifiers and project identifiers are retained across retries.

| Module | Responsibility |
| --- | --- |
| `src/sessions/AccountSession.tsx` | Public board, account menu, and server session lifecycle |
| `src/sessions/contracts.ts` | Session response validation and safe callback messages |
| `src/api/client.ts` | Actual HTTP/GraphQL requests and cookie/CSRF handling |
| `src/api/types.ts` | Re-exports of the published contracts |
| `src/lib/brief.ts` | Guided field validation and minor-unit conversion |
| `src/lib/persist.ts` | Account-scoped browser draft state |
| `src/board/` | Release intake, source previews, and board navigation |
| `src/features/IntakeAnalysis.tsx` | Model replies and provider-observed source fields |
| `src/features/Brief.tsx` | Guided input and server-acknowledged brief persistence |

Use the root README's live HTTP check for runtime acceptance. Pure parser checks
are separate regression checks and do not stand in for backend integration testing.

Run the production build and focused regression checks:

```sh
npm --prefix frontend run build
npm --prefix frontend run check:session
npm --prefix frontend run check:links
npm --prefix frontend run check:brief
npm --prefix frontend run check:persist
```

Real Google and Apple authorization still requires configured credentials and user
consent. Parser checks do not claim a successful external provider login.
