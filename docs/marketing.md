# Campaign marketing

Marketing opens on the promotion plan. The menu also includes audience ideas, places to share, copy and results. Guests see their existing brief
recommendation. Account holders can explore public pages, generate a strategy,
save drafts, publish listening links and enter results independently.

## Costs and evidence

Music projects include listening links, music outlets and listener reports.
Other campaigns use topic-specific searches, pitches and results without music metrics.

**Create promotion plan** makes one structured request for the current brief. It requests
at most 850 output tokens from the configured Ollama or Claude client with a
60-second timeout. The prompt contains bounded release fields, the proposed
channel test, budget availability and any funded categories. Chat logs, page bodies, URLs,
contact lists, rates and raw provider payloads stay out of the prompt.

The project operation lock prevents overlapping generations. Successful copy is
stored once per brief, after an ownership and revision check. The same action
then returns saved data. Invalid copy, an unavailable provider or a changed
revision produces an explicit failure. There is no automatic model retry.
The strategy covers launch stages, geography, participation, organic and paid
experiments, a decision rule, two audience hypotheses and reusable English
promotion copy. A placement draft combines this copy with the inspected domain,
matching terms and a channel-specific request. Only saved placement edits persist.
The application never sends drafts or purchases ads.

**Find opportunities** submits an editable channel and market query or a direct
HTTPS page to the existing [Chromium worker](browser-collection.md). It requires
no model call or ScrapeCreators credits. Review the query before submission.
Automatic searches inspect at most three candidate URLs on the initial pass.
The session deadline, recovery rules, navigation limit and egress checks still
apply. Manual sessions accept guidance from the viewer.

Only readable original captures appear as candidates. Each matching brief term
adds one point, up to two points. A submission or contact cue and a visible
email each add one point. These four signals order pages for human review.
The first visible address may be unrelated to submissions. Fee excerpts are
unverified. A saved fee is user-confirmed in integer EUR cents. Null means
unknown and zero means free. Compare tactics on similar-artist and trend pages
using the quoted source excerpts. Audience also summarizes existing TikTok
samples for the current brief. These samples cannot establish a market trend.

## Operations

The session endpoint is `/api/marketing/<project UUID>/<brief UUID>/`. GET
reads the workspace. GET with `?watch=<job UUID>` reads only an owned job
status while a search runs. POST requires a CSRF token and one
[typed action](../contracts/types/marketing.ts).

| Action | Effect |
| --- | --- |
| generate | Save or reuse one validated strategy. |
| discover | Admit one scoped search using a retry UUID. |
| placement | Save stage, fee, notes and pitch for an owned capture. |
| result | Replace a channel's daily observations for the specified date. |
| publish | Create a public smart link for up to five canonical music URLs using a retry UUID. |
| disable | Revoke a public page and all its redirects, including pages from earlier briefs of this project. |

The workspace reads the latest twelve searches, up to 180 captures with tracked
placements first, and the latest 365 daily entries. A new brief starts a separate
plan and results history. Published links stay available until disabled.

A published page at `/api/marketing/listen/<page UUID>/` shows the title, artist
and service choices. Each destination counts outbound requests atomically before
redirecting to a stored, canonical track URL. Counts include repeat requests
and bots. They cannot establish unique listeners or streams.

The seven-day report compares user-entered daily increments by channel. The
report computes cost per new listener only when all entries contain measured
listener counts and the total is positive. Week-over-week recommendations
require complete comparable periods. The arithmetic uses no model requests.
There is no background polling of third-party analytics or ad account access.

## Verification

Apply migration `0008_marketing_workspace` and rebuild both web and browser
images through the existing Compose setup. Run the isolated marketing and
browser job suites along with `npm --prefix frontend run check:marketing`.
Live browser validation requires the dispatcher, sandbox worker, Redis and
egress service described in the Chromium guide.
