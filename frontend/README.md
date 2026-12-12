# AKVA CLUB frontend

React, TypeScript, and Vite. Node 24 or newer is required.

```sh
npm --prefix frontend ci
npm --prefix frontend run dev
npm --prefix frontend run build
```

Vite serves `http://127.0.0.1:5173` and proxies `/api` to the deployed API at
`https://tiktok.akva.club`. The proxy rewrites cookie domains and the `Origin`
header so sessions and CSRF work from the local host.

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

The start screen accepts a single track link. The `POST /api/intake/draft/` sequence
opens a proposed campaign, its estimated EUR budget and all five cards. TikTok
requires sign-in and displays the lookup price on the submit button. An error
keeps the submitted link available for a deliberate retry.

Guests keep signed proposals locally and can read each card's recommendation
before signing in. Signed-in users receive a project ID,
brief revision ID and conversation ID from that one submission. Signing in moves
guest conversations to the account using the signed source and latest proposal.
The board chat keeps the conversation history and supports optional questions and
edits. Opening a card never sends a message. See [intake](../docs/intake.md).

Each account card opens directly from a saved brief. Opening a card never starts
generation, paid discovery or a Chromium job. Paid actions show their credit cost.

| Card | Starting point and optional data |
| --- | --- |
| Creators | The creator recommendation and keyword query lead to scored matches, audience checks, a shortlist and invitation drafts. |
| Content plan | Generate a seven-day calendar and two scripts from the brief. Select a saved search to include its references and matching shortlisted creators. |
| Budget | The proposed allocation, reserve and available funds use integer EUR cents. Known creator rates refine the remaining balance. |
| Video | Explore the proposed concept and research video descriptions. Templates and rendering are unavailable. |
| Marketing | Edit a query based on the track, genre, keywords and target markets. The browser remembers the last Chromium job per account and project in this tab. |

| Module | Responsibility |
| --- | --- |
| `src/sessions/AccountSession.tsx` | Public board, account menu, and server session lifecycle |
| `src/sessions/contracts.ts` | Session response validation and safe callback messages |
| `src/api/client.ts` | Actual HTTP/GraphQL requests and cookie/CSRF handling |
| `src/api/types.ts` | Re-exports of the published contracts |
| `src/projects/useProject.ts` | Loads the release's saved project for the sections |
| `src/app/` | Application shell: `App.tsx` and `Sidebar.tsx` (release history, sections, archive) |
| `src/sessions/persist.ts` | Account-scoped browser draft state |
| `src/board/` | Release intake, source previews, and board navigation |
| `src/browser/` | Live Chromium frames, controls, source captures, and response validation |
| `src/intake/` | Validates proposals and syncs conversations and optional edits |
| `src/briefs/Brief.tsx` | Displays observations, proposed actions, markets and budget |
| `src/creators/Creators.tsx`, `src/outreach/Draft.tsx` | Creator search, audience, shortlist, and invitation draft |
| `src/campaigns/Plan.tsx`, `src/creators/Budget.tsx` | Campaign plan and creator rates |
| `src/research/Research.tsx`, `src/videos/Video.tsx` | Video concept and idea research |
| `src/research/Marketing.tsx` | Channel tests and public source research |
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
npm --prefix frontend run check:intake
npm --prefix frontend run check:summary
```

Real Google authorization still requires configured credentials and user
consent. Parser checks do not claim a successful external provider login.
