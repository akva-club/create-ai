# Architecture and API

A **project** belongs to an account. Its **brief revisions** preserve the
artist's decisions over time. Search runs, calendars and video templates
record the brief that produced them. Reopening an old plan can therefore
show different markets or recommendations from the current brief.

## Runtime

The [Compose stack](../compose.yaml) runs seven backend services. The
[Nginx frontend](../frontend/nginx.conf) and [video worker](../infrastructure/video-worker/README.md)
have independent lifecycles.

| Component | Responsibility |
| --- | --- |
| Frontend | React serves the board in the browser. Nginx serves the compiled app and proxies HTTP and WebSocket traffic under `/api/` to `web:8000`. |
| `web` | Uvicorn runs Django ASGI, Strawberry GraphQL and Channels. It validates sessions and inputs, calls models and providers, and runs FFmpeg for MP4 export. |
| `postgres` | Stores accounts, conversations, project revisions, source snapshots, credit reservations, job state and events. |
| `dispatcher` and `redis` | The dispatcher publishes committed browser jobs from a PostgreSQL outbox to the Redis-backed Celery queue and recovers expired leases. |
| `browser` and `egress` | A sandboxed Chromium worker inspects public pages. Its internal network reaches public HTTPS destinations through the egress proxy. |
| `redis-stream` | Keeps recent browser frames in memory. Slow or disconnected viewers can miss frames. PostgreSQL retains the job events and captures. |
| External GPU worker | Polls the authenticated worker API for soundtrack, lyrics and clip jobs. Returns files or an explicit failure. |

The server stores database files in `data/postgres/docker/`, media in
`data/uploads/` and Chromium artifacts in `data/browser/`. Redis broker
data lives in the `broker-data` volume. Preserve the database and associated
files together when backing up projects.

## Request paths

The [URL configuration](../backend/urls.py) owns HTTP routes and
[ASGI](../backend/asgi.py) owns the WebSocket route. Keep trailing slashes
as shown. Browser writes require the session's current CSRF cookie and
`X-CSRFToken` header, or the Google form token. The video worker uses a
separate bearer token.

| Entry point | Purpose and contract |
| --- | --- |
| `GET /api/health/` | Checks PostgreSQL. Returns 200 on success or 503 if unavailable. |
| `GET /api/session/`, `DELETE /api/session/` | Read identity and provider availability or log out. [Google setup](setup.md#configure-google-sign-in) |
| `POST /api/session/guest/` | Start or reuse a [private workspace](../contracts/interfaces.md#guest-and-google-sessions) with full campaign access. |
| `POST /api/intake/draft/`, `POST /api/intake/` | Advance a signed draft or analyze a task. [Intake](intake.md) |
| `/api/conversations/` | Store workspace conversations, messages and facts. [Types](../contracts/types/intake.ts) |
| `POST /api/graphql/` | Read projects and history or change briefs, creators, budgets, plans, research and video. [Schema](../contracts/graphql/) |
| `GET /api/projects/{id}/export?format=md` | Download the owned project's saved data. JSON is the default. Export reads the database without provider calls. |
| `POST /api/uploads/`, `GET /api/uploads/{id}/audio/` | Store one audio file or read the owner's copy. |
| `/api/browser/`, `/api/browser/{id}/` | Create, monitor and control a Chromium session. [Browser types](../contracts/types/browser.ts) |
| `/api/marketing/{projectId}/{briefId}/` | Read the workspace or submit one [marketing action](marketing.md). |
| `/api/videos/` | Serve owned clips and renders and handle [worker requests](video.md). |

GraphQL clients must check `errors[].extensions.code` even with HTTP 200.
Other HTTP errors return `code` and `message`. The [frontend client](../frontend/src/api/client.ts)
handles cookies and response errors. [Domain modules](../backend/core/) own
their operations. [Application configuration](../backend/core/application.py)
supplies shared provider, model and storage clients.

## Writes and retries

| If a request returns | How to continue |
| --- | --- |
| `STALE_BRIEF` or `CONVERSATION_CHANGED` | Load the latest conversation and project. Check if the message already went through. |
| `STALE_BUDGET` | Reload the project and reconcile the split against the latest creator rates. |
| `STALE_PLAN` | Fetch the plan's new revision before editing the selected script. |
| `OPERATION_IN_PROGRESS` | Wait for the active project operation. Investigate an interrupted run before retrying. |
| `IDEMPOTENCY_CONFLICT` | Check that the retry key belongs to the same payload. New operations need new keys. |

Long project operations take a [persistent lock](../backend/core/common/operations.py)
and perform external calls outside database transactions. A project lock,
a browser lease and a video job claim each have [different recovery rules](deployment.md#diagnose-a-failure).

## Browser research

Any artist can watch a source search during intake or use Marketing
to guide one. A submitted job and its outbox entry are stored together.
The worker opens an isolated session, records ordered events and saves
the original page and a text excerpt. Treat excerpts as external data.
Review the original page before relying on its claims.

- `POST /api/browser/` accepts a `target` and a UUID `key`. Repeating the same
  submission key and payload returns the existing job.
- `GET /api/browser/{id}/` returns the current job, execution epoch and captures.
  Connect to `WS /api/browser/{id}/stream/` with an allowed origin and the
  owner's session cookie to receive events and JPEG frames.
- `POST /api/browser/{id}/` accepts a control `action`, current `epoch` and
  command `key`. Use `pause`, `resume`, `cancel`, `finish` or `guide`. Manual
  guidance also requires a target. Closing the viewer leaves the job running.
- The [runtime limits](../backend/settings.py) allow 20 outstanding jobs and
  two running sessions across the database. The default worker handles one
  session at a time. The 180-second deadline includes the queue wait.
  A new worker must acquire a new epoch to take over an expired lease.

A blocked source or search produces `SOURCE_BLOCKED` or `SEARCH_BLOCKED`.
The user can choose another public URL. Signing out revokes stream access.
