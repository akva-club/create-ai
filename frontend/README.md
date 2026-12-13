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

The app reads the [server session](../contracts/interfaces.md#guest-and-google-sessions)
and opens a private guest workspace automatically when needed. It verifies
the workspace before showing saved drafts, then loads conversation history.
An expired session or sign-out opens a fresh workspace. Guest work is
accessible while the session cookie is valid.

When Google is configured, the account menu offers optional sign-in. A form
posts the current CSRF token to the canonical `authOrigin`. The app reads
the new identity after the callback. Credentials and provider tokens stay
out of localStorage.

The start screen accepts a link or an audio upload. The server validates
the source and retrieves its metadata. The `POST /api/intake/draft/` sequence
opens a proposed campaign, its estimated EUR budget and all five cards.
TikTok lookup prices appear on the submit button. An error keeps the
submitted link available for a deliberate retry.

Choose **skip the brief** to explore the board without a source. Each card
explains what it does, why its data is missing and how to get started.
**Add a link** returns to the project link field, including on the phone's
Chat screen. Opening a guide makes no search or generation request.

Each completed brief includes a project ID, revision ID and conversation ID.
Google sign-in transfers guest work without another source lookup.
The board chat keeps the conversation history and supports optional questions and
edits. At viewport widths of 980px and above, cards open beside the chat. Each
pane scrolls independently and the chat stays available during navigation.
On narrower screens, cards open full width. Opening a card never sends a message.
See [intake](../docs/intake.md).

Each campaign card opens directly from a saved brief. Opening a card never starts
generation, paid discovery or a Chromium job. Paid actions show their credit cost.
During AI requests a line moves across the top of the screen and stays visible
until all pending model requests finish. The video panel above Credits tracks
scene generation across projects and opens the corresponding template. A toast
announces completion once every scene is ready.

| Card | Starting point and optional data |
| --- | --- |
| Creators | Set activity and reach filters, review profiles and saved audience reports, shortlist creators and draft invitations. Play recent posts and the matching video in the same TikTok viewer as Marketing. |
| Content plan | Choose a goal, resources and cadence for 7, 14 or 30 days. Edit, lock, reschedule or rewrite individual posts. Start video generation from a saved script. Link published videos and request metrics explicitly. |
| Budget | [Plan a budget](../docs/budget.md), compare packages, simulate outcomes and track payments in integer EUR cents. |
| Video | Find ideas from TikTok captions, preview and adjust three scenes, and create a 15-second MP4. Open previous renders or download them from the editor. |
| Marketing | [Find opportunities](../docs/marketing.md), preview TikTok posts, build a strategy and promotion kit, track pitches and publish smart links. |

| Module | Responsibility |
| --- | --- |
| `src/sessions/AccountSession.tsx` | Public board, account menu, and server session lifecycle |
| `src/sessions/contracts.ts` | Session response validation and safe callback messages |
| `src/api/client.ts` | Actual HTTP/GraphQL requests and cookie/CSRF handling |
| `src/api/types.ts` | Re-exports of the published contracts |
| `src/projects/useProject.ts` | Loads the release's saved project for the sections |
| `src/app/` | Application shell: `App.tsx` and `Sidebar.tsx` (release history, sections, archive) |
| `src/sessions/persist.ts` | Workspace-specific browser draft state |
| `src/board/` | Release intake, source previews, and board navigation |
| `src/browser/` | Live Chromium frames, controls, source captures, and response validation |
| `src/intake/` | Validates proposals and syncs conversations and optional edits |
| `src/briefs/Brief.tsx` | Displays observations, proposed actions, markets and budget |
| `src/creators/Creators.tsx`, `src/creators/CreatorProfile.tsx`, `src/outreach/Draft.tsx` | Creator search, TikTok profiles, audience, shortlist, and invitation draft |
| `src/campaigns/Plan.tsx`, `src/creators/Budget.tsx` | Campaign plan and interactive release budget |
| `src/research/Research.tsx`, `src/videos/` | Idea research, scene previews, audio selection, MP4 render history and timeline editing |
| `src/marketing/` | On-demand strategy, TikTok previews, source review, promotion kit and listening links |
| `src/integrations/costs.ts` | Provider credit cost estimates |
| `src/common/` | UI primitives (`ui.tsx`), formatting (`format.ts`), base styles |

Each domain keeps its stylesheet next to its components; `src/styles.css` only sets the import order.

Use the [live HTTP checks](../docs/testing.md) for runtime acceptance.
The parser checks below cover isolated regressions.

Run `uv run python -m scripts.check_board_preview --url http://127.0.0.1:5173/`
against an isolated frontend and backend to check the guides and connectors.
Each browser context creates a guest workspace, so use a disposable database.
Use `--channel chrome` to run with installed Chrome.

Run the production build and focused regression checks:

```sh
npm --prefix frontend run build
npm --prefix frontend run check:activity
npm --prefix frontend run check:marketing
npm --prefix frontend run check:session
npm --prefix frontend run check:brief
npm --prefix frontend run check:board
npm --prefix frontend run check:persist
npm --prefix frontend run check:intake
npm --prefix frontend run check:summary
npm --prefix frontend run check:budget
npm --prefix frontend run check:clip
npm --prefix frontend run check:generation
```

Real Google authorization still requires configured credentials and user
consent. Parser checks do not claim a successful external provider login.
