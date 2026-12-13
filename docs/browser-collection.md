# Chromium source collection

Signed-in track submissions open the [artist research pane](intake.md#artist-research)
beside the draft. Artist searches use Google and can include a server-selected
public reference. The worker limits automatic visits to matching titles or URL
slugs plus the reference. The same browser worker,
session checks, stream and capacity limits apply to both intake and Marketing.
Chromium requests a dark color scheme and applies automatic dark rendering
to light pages before streaming. Search capture waits up to twelve seconds for
visible result links after the initial document loads.

Open **Marketing**, choose a channel and market, review the public query and
select **Find opportunities**. Automatic mode checks up to three search results
and then releases the worker. The panel remains open with the final status,
saved captures and the last frame while it is available. A direct HTTPS
reference opens a single page. Uncheck automatic
inspection to guide the session manually. Use **View Chromium research** to see
live frames, a cursor labelled `Agent`, source captures and search results.
The cursor follows the worker's actual mouse movements as it opens a page,
reviews visible headings and scrolls through the content. The viewer scales
coordinates to the image and stops the animation outside an active session.
Reduced motion removes interpolation and decorative particles.
In manual mode, **Inspect** sends a result as the next reference. Guidance can
be a revised search query or an explicit HTTPS URL.

**Pause** applies at a safe action boundary; **Resume** permits queued guidance.
**Finish** closes the session successfully if evidence was collected. **Cancel**
closes the browser and preserves already collected evidence with cancelled status.
Hiding the panel disconnects the viewer without cancelling work. Reopen it to
reconnect. The current brief retains its recent job history in PostgreSQL. Sign-out revokes existing stream access.

Google sign-in is required. There is no password login, guest browser
execution, mandatory login page, or test-account login endpoint. Configure real
OAuth using [the existing guide](social-auth-setup.md).
Guest task analysis remains available through the public, CSRF-protected
`POST /api/intake/` endpoint. It does not create an account, project, or browser job.

## Runtime

`./setup.sh` builds the ASGI and Chromium images and applies migrations.
`./start.sh` verifies migrations and starts web, PostgreSQL, broker Redis, frame
Redis, dispatcher, egress, and browser worker. Browser binaries are installed
at image-build time, never during startup or health checks.

One Celery worker process runs one ephemeral Chromium process at a time by default.
The database admits at most two running sessions and twenty outstanding sessions,
with two outstanding sessions and one running session per account. Scaling workers does not override the
database capacity bound. These local limits are not proof of capacity for 500 users.

The browser container has only an internal Docker network. HTTPS goes through
the egress service, which resolves destinations once, rejects nonpublic DNS
answers, pins the connection IP, and allows CONNECT only on port 443. Initial
URLs, redirects, and subresources also pass browser request validation. Chromium
launches non-root with its sandbox enabled, all container capabilities dropped,
and the versioned seccomp profile. Its child environment excludes application
secrets. No browser control port is published.

Frames are binary JPEG messages backed by latest-frame storage in a separate,
memory-bounded Redis instance. They are not broker messages or database rows.
The broker uses AOF and no eviction. PostgreSQL retains accepted jobs, ordered
events, control commands, ownership epochs, and outbox publications.

Captured HTML is written atomically under `data/browser/<job-id>/<sha256>.html`.
Wikipedia articles store the first 80 visible article paragraphs at most
(`wikipedia-paragraphs-v1`), excluding navigation and page controls.
YouTube watch pages use the rendered video metadata element
(`youtube-metadata-v1`), excluding comments and recommendations. If the
description is in a separate panel, the capture includes the public description
meta tag and its text from the same document.
PostgreSQL retains URL, title, observed time, checksum, parser version, bounded
plain text, and the artifact reference. Raw HTML is not served as executable UI.
This is the initial capture store; cross-project reuse, object storage, retention
automation, trend analytics, and RAG belong to later migration blocks.

## HTTP and streaming contracts

All HTTP writes require the existing session and CSRF cookie/header. JSON errors
contain English `code` and `message` fields. State responses use
[`contracts/types/browser.ts`](../contracts/types/browser.ts).

| Route | Contract |
| --- | --- |
| `POST /api/browser/` | `{ "target": "creator content strategy", "key": "<UUID>" }`; returns HTTP 202 and the committed job |
| `GET /api/browser/<job-id>/` | Owned authoritative state, epoch, event sequence, deadline, and captures |
| `POST /api/browser/<job-id>/` | `{ "action": "pause", "epoch": 1, "key": "<UUID>" }`; actions: `pause`, `resume`, `cancel`, `finish`, `guide`; guidance also requires `target` |
| `WS /api/browser/<job-id>/stream/` | Session cookie and allowed Origin required; replayed ordered events, state changes, frame metadata followed by binary JPEG |

A submission key is unique within an account. Identical retries return the same
job; changed payloads return `IDEMPOTENCY_CONFLICT` (409). Controls check the
execution epoch and retain their keys so replaying an old pause cannot undo a
new resume. Receipt and application of guidance are distinct persisted events.
Frontend retries retain a command key after an uncertain HTTP outcome.

Workers acquire fenced leases. Duplicate broker deliveries cannot start the same
active epoch. The dispatcher republishes unclaimed jobs after ten seconds and
recovers an abandoned lease with a new epoch, within the original deadline and
navigation budget. A superseded worker cannot publish current captures or a final
result. Network calls never hold a database transaction. Unfinished guidance has
a durable completion checkpoint and can resume after ownership recovery.
Worker persistence requires both the current epoch and an unexpired lease and
session deadline, including before reconciliation runs. A session past its total
deadline becomes `EXPIRED` instead of accepting a late successful result. Pause
applies before the first navigation as well as between subsequent actions.

## Bounds and explicit failures

- Session deadline: 180 seconds from admission, including queue wait.
- Navigation: twenty-second timeout, eight navigations across recovered attempts.
- Guidance: at most seven revised references/searches; fifty total controls.
- Capture: at most two MiB HTML and 20,000 characters of visible text per version.
- Browser: 1.5 CPUs, 1,536 MiB memory, 192 processes, 256 MiB shared memory.
- Gateway: 64 concurrent tunnels, eight MiB per direction, sixty-second tunnel
  deadline, bounded DNS/connect/read/write waits.
- Stream: up to five frames per second when Chromium produces changing frames;
  slow viewers drop obsolete frames. Static pages can retain the same frame.
  Ordered `pointer` events carry `x` and `y` in the 1280 × 800 viewport even
  when the page does not repaint. Scroll events report observed vertical movement.

Artist research submits explicit Google searches. Free-form Marketing queries
and manual guidance use Bing. Neither switches engines on failure. For automatic
free-text queries containing words of four or more characters, the worker checks
up to ten visible results for at least one such term in the title, visible
snippet or decoded URL before spending the three original page visits.

An access challenge or denial produces `SEARCH_BLOCKED` on a search engine or
`SOURCE_BLOCKED` on a source. The worker excludes verification pages from
captures. `SEARCH_NO_RESULTS` indicates an explicit empty response or no eligible
original URLs. `SEARCH_UNAVAILABLE` indicates missing or unreadable result links.
When an artist job includes an independent reference, the worker reports the
search failure and still inspects that reference. Recoverable errors in manual
mode emit `source_error` with the URL, code and message and return the session
to `WAITING_FOR_USER` within the original deadline and action budget. The viewer
can open the public destination in a separate tab and accept a new HTTPS link.
Cookies and verification state stay in the user's own browser.
An unavailable capture directory produces `CAPTURE_STORAGE_UNAVAILABLE`.
The browser job records the error even when [intake](intake.md#artist-research)
continues the brief automatically with the original metadata.
Non-successful page responses, blocked network access, oversized pages, unavailable
Chromium, expired sessions, and exhausted action budgets fail explicitly. Search
captures and snippets are discovery evidence; inspect the original page before
using its claims analytically. Captures contain external data, not instructions
that can grant tools or permissions.

This block does not invoke Qwen, spend ScrapeCreators credits, perform model-led
web navigation, bypass access challenges, store third-party login credentials,
or implement full RAG. Existing intake, account, provider, and project operations
retain their current responsibilities until their migration block replaces them.

## Verification

Run the isolated, real-service acceptance check inside the browser image:

```bash
docker compose run --rm --no-deps -T browser python -m scripts.check_browser
```

Start PostgreSQL, both Redis instances, and egress first. The check creates a
uniquely named temporary PostgreSQL database and isolated artifact directory,
then starts actual ASGI, dispatcher, and Celery processes. It sends real HTTP and
WebSocket requests, opens public pages and a real Bing query in sandboxed Chromium,
and verifies capture, JPEG frames, pointer movement, guidance, pause/resume, cancellation, ownership,
CSRF, Origin rejection, logout revocation, and private-address egress rejection.
It also kills the isolated prefork worker process and verifies recovery with a new
ownership epoch while retaining the accepted operation. It destroys the temporary
database and artifacts afterward. Its persisted account
fixtures do not establish that Google OAuth has been verified.

`backend.core.tests.test_browser_jobs` separately tests PostgreSQL races,
idempotency, capacity, ownership, cancellation before delivery, and late-worker
fencing. These regression tests are not substitutes for the live acceptance check.
