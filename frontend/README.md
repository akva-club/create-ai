# AKVA CLUB frontend

React, TypeScript, and Vite. Node 24 or newer is required.

```sh
npm --prefix frontend ci
npm --prefix frontend run dev
npm --prefix frontend run build
```

Vite serves `http://127.0.0.1:5173` and proxies `/api` to the actual Django service at
`http://127.0.0.1:8000`. Start the Docker API first and configure Google
using [the provider setup guide](../docs/social-auth-setup.md).

The public board opens immediately. Its account menu offers Google
server-side OAuth for both signup and login, without a separate authentication page. It submits a real form to the canonical `authOrigin` returned by the session
API and reads the confirmed session after the callback. Google sign-in is explicitly
unavailable when its configuration is missing. No password form, browser provider SDK, or token-login
endpoint is used. Credentials and provider tokens are never stored in localStorage.
The API client validates session responses, reads current CSRF cookies, and reports
transport or domain failures. Session loading and connection errors stay in the
account menu and never replace the board. An expired session switches to guest drafts
until the server confirms the current identity; protected server actions still
require authentication.

The release board keeps guest drafts separate from account-scoped browser drafts.
The home input sends tasks and supported source URLs to the actual Qwen-backed
intake endpoint. Responses and observed source fields remain in the current draft.
Source or model failures are shown explicitly; no model response is simulated. The brief chat
sends every message to the same intake endpoint and shows only the model reply. Confirmed artist/title, audio upload, project
creation, and brief saving use actual API requests. A revision is marked saved and
board navigation is unlocked only after the backend acknowledges persistence.
Uploaded audio identifiers and project identifiers are retained across retries.

After the brief, the release sections read the saved project and run explicit
actions: Creators (search, metrics refresh, audience check, shortlist, invitation
draft), Plan (campaign generation), Budget (creator rates against the brief budget)
and Video (idea research and regrouping). Paid actions show their credit cost on
the button. Video templates and renders are not in the published backend contract
yet, so the Video section offers research only.

| Module | Responsibility |
| --- | --- |
| `src/sessions/AccountSession.tsx` | Public board, account menu, and server session lifecycle |
| `src/sessions/contracts.ts` | Session response validation and safe callback messages |
| `src/api/client.ts` | Actual HTTP/GraphQL requests and cookie/CSRF handling |
| `src/api/types.ts` | Re-exports of the published contracts |
| `src/projects/useProject.ts` | Loads the release's saved project for the sections |
| `src/app/` | Application shell: `App.tsx` and `Sidebar.tsx` (release history, sections, archive) |
| `src/briefs/briefForm.ts` | Brief field validation and minor-unit conversion |
| `src/sessions/persist.ts` | Account-scoped browser draft state |
| `src/board/` | Release intake, source previews, and board navigation |
| `src/browser/` | Live Chromium frames, controls, source captures, and response validation |
| `src/intake/` | Model replies and provider-observed source fields |
| `src/briefs/Brief.tsx` | Brief chat with the intake model and server-acknowledged brief persistence |
| `src/creators/Creators.tsx`, `src/outreach/Draft.tsx` | Creator search, audience, shortlist, and invitation draft |
| `src/campaigns/Plan.tsx`, `src/creators/Budget.tsx` | Campaign plan and creator rates |
| `src/research/Research.tsx`, `src/videos/Video.tsx` | Idea research and the video template studio |
| `src/uploads/musicLink.ts` | Music link parsing |
| `src/integrations/costs.ts` | Provider credit cost estimates |
| `src/common/` | UI primitives (`ui.tsx`), formatting (`format.ts`), base styles |

Each domain keeps its stylesheet next to its components; `src/styles.css` only sets the import order.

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

Real Google authorization still requires configured credentials and user
consent. Parser checks do not claim a successful external provider login.
