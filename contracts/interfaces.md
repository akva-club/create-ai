# Public interfaces

The supported SDL is composed from `contracts/graphql/*.graphql`. TypeScript data
contracts live in `contracts/types/`, exported through `contracts/types.ts`.
Export SDL with `python -m backend.core.api.contract`.

## Operations

Queries: health, projects, project, projectHistory, creatorSearchProgress,
ideaResearchPlan, providerQuota, videoReferenceOptions.
Mutations: createProject, saveBrief, setShortlist, setCreatorRate, applyBudget,
recommendBudget, suggestCreatorDirections, searchCreators,
verifyAudience, refreshCreatorMetrics, saveOutreachDraft, generateCampaign,
continueCampaign, saveCampaignPost, regenerateCampaignPost, refreshCampaignPost,
runIdeaResearch, regroupIdeaResearch, createVideoTemplate, generateSceneClips,
matchClipsToLyrics, fetchSoundtrack, and renderVideo.

`DomainError(code, message)` maps to GraphQL errors/extensions/code. All authored
messages are English. HTTP writes retain CSRF protection. Domain edits verify the
session and project ownership; foreign and unknown resources have identical errors.

## Guest and Google sessions

`GET /api/session/` returns the [session state](types/sessions.ts) and sets
the CSRF cookie. When both `user` and `guestId` are absent or null, send a
bodyless `POST /api/session/guest/` with the current `X-CSRFToken`. Repeating
the request keeps the active workspace. Read the updated CSRF cookie on writes.

Guests receive `authenticated: false`, `user: null` and a `guestId` for local
storage. The HTTP-only session cookie identifies the owner for HTTP and
WebSocket operations. Both guests and Google users can use every campaign tool.
Google sign-in transfers the active guest's work to the verified account.
The new session includes `transferredGuestId` so this browser can move the
matching sidebar folders and selected project into the account history.
`DELETE /api/session/` ends either session and requires CSRF.

## Campaign budgets

`Project.budget.version` is an opaque concurrency token for the current brief,
applied revision, shortlist identities and individual rate edits. `budget.plan` is
null until the first allocation is applied. Use `applyBudget(projectId, input)`
with the current token and exactly one package per shortlist member. Provide all
four integer percentages, totaling 100, expenses and nullable simulation inputs.
All EUR amounts use cents. Reserve and conversion rates use basis points.
The mutation returns the updated project. A stale token produces `STALE_BUDGET`.
Both this mutation and individual rate updates enforce the applied category limits.

`recommendBudget(projectId, version)` requests a strategy, rationale and next step
from the configured model using the saved scenario. This mutation does not apply
the recommendation. See [campaign budget](../docs/budget.md) for calculation and
revision rules. Apply migration `0009_campaign_budget` before updating clients.

## Domain contracts

`ProjectData`, `TrackData`, `BriefData`, and `BudgetData` define structured domain
values. UUIDs are validated through `common.validation.identifier`.
`projects.services.owned` checks authorization and optionally takes a project row lock.
`creators.services.result_creator` requires membership in persisted project matches.

Money changes lock the same project row. Reserve is
(budgetMinor*reserveBps+9999)//10000. Unknown rates remain distinct from zero.
Shortlist replacement retains surviving rates and order; removal and readdition
create a new entry with an unknown rate. Brief revisions are sequential and preserve
previous values.

Outreach drafts are immutable revisions of nonblank user text, up to 4000 characters.
The invitation editor uses only the recipient's latest draft or a campaign bound
to the same project and recipient. Generated addressing uses an English greeting.
Nothing is sent to creators.

## TikTok profiles

`CreatorSnapshot.followingCount` and `likeCount` are nullable decimal strings
for profile totals. `verified` is a nullable boolean. Only an explicit true value
marks the account as verified. `VideoSnapshot.coverUrl` is an optional HTTPS
image location that may expire. Earlier searches return null for missing fields.
These fields use the existing profile and video responses, with no change to
search charges or scoring. Deploy the updated GraphQL schema before the frontend.

## Creator search and progress

`suggestCreatorDirections` takes a project and a seed string. The user can review
the model's topics before calling `searchCreators` with one to four comma-separated
topics and optional `CreatorFiltersInput`. The standard limit is 12 credits.
Only `expanded: true` selects 24 credits. Search runs store filters and evidence
in their existing result JSON. Historical rows remain unchanged and expose
empty direction and exclusion lists and nullable source video and discovery data.

`CreatorDiscovery.search` saves `SearchProgress` counters on its RUNNING run.
SEARCH collects recent videos. ENRICH reports cumulative `candidates`, `profiles`
and `enriched` across verification batches. `creatorSearchProgress` returns them
with charged credits while the operation holds the project lock, otherwise null. `providerQuota` reads the local credit ledger and never calls the provider.

## Campaign lifecycle

`generateCampaign(projectId: ID!, searchRunId: ID, options: PlanOptionsInput)`
creates a version from the latest brief. The default is three posts in seven days.
The optional creator search and video research run must match that project and
brief. With no recipient, assignments and both invitation fields are null.

Each request writes up to three complete posts. A successful response is
`DRAFT` until the post count reaches `targetPosts`, then `OLLAMA`. A failed
opening request records `FAILED` without a result. A failed continuation
preserves the draft. `continueCampaign` requests the next batch.

The continuation and post mutations require `projectId`, `runId` and the
last read result `revision`. A stale request fails before inference or credit
use. Post mutations also take the stable `scriptId`. `saveCampaignPost` accepts
a complete `PostEditInput`. `regenerateCampaignPost` replaces one editable
script. `refreshCampaignPost` requests a paid observation for a published video.
Each successful change increments the revision. Calendar dates may move while
script IDs remain stable. Older saved calendars without `options` remain readable.

See [campaign integration](../docs/campaign-integration.md) for the controls,
credit costs, comparison method and failure behavior.

## Video generation from a post

`createVideoTemplate(projectId, source)` accepts a language and an optional
`source.campaignPost` containing `runId`, `revision` and `scriptId`. This source
is mutually exclusive with research ideas and reference videos. The server
checks the owned plan and revision before inference and reads the saved script.
The returned `data.campaignPost` adds the original date and task to those IDs.
Existing templates without a campaign post omit this field.

The template and three `CLIP` jobs are committed together. Read `project.videoJobs`
newest first by template and scene. All three latest jobs must be `READY` for
generation to be complete. Exporting the MP4 uses a separate `renderVideo` call.

## Idea research lifecycle

`IdeaResearch.plan` validates 1-3 queries and a 7- or 30-day window and returns the
upper credit estimate. An empty query list requests suggestions from the latest
brief. Suggestions and estimates require no provider or model configuration.
Only the GraphQL field `availableToSpend` reads the configured credit ledger.

`IdeaResearch.run` holds the project operation lock, requires one spendable credit
per query, fetches the query pages in parallel, and saves one `IdeaResearchRun`
whose ID is the operation ID. No query page starts after 55 seconds; the model gets
the rest of the 200-second budget, at most 180 seconds, as up to three calls of
one idea each, at most 60 seconds per call; a call that fails keeps the earlier ideas. An empty sample skips the
model (`NOT_RUN`, `INSUFFICIENT_DATA`). A model or validation failure is saved as
generation mode `FAILED` with the paid sample kept; the run is returned, not raised.
A run whose every page failed is saved `FAILED` and raises the first page error.

`IdeaResearch.regroup` saves a new `SAVED_DATA` run with the parent's sample, window,
brief, and statistics, a parent reference, and new ideas. It charges no credits and
makes no provider or balance calls.

`pinned_inspiration(project, researchRunId, ideaId)` returns a generated idea of the
project's research for a video template; `payload()` is the template `inspiration`.

## Storage and reads

Models retain their existing core app label, tables, database constraints, UUIDs,
and historical PROTECT relationships. Setup and migrations do not seed product data.
Existing search, audience, research, template, and render records remain readable.

Each domain serializes its records. Public fields are projected through the supported
SDL and explicit JSON allowlists. Project history and exports use database data only;
provider clients are never called during reads. Internal context, storage paths,
cache keys, and unknown vendor fields are excluded.

History is ordered by descending creation timestamp and identifier, briefs by version,
and shortlist entries by ascending creation order. Audience reads use the latest
snapshot per creator; exports retain older source snapshots. Age flags are calculated
in copies from retrievedAt and CACHE_TTL_SECONDS. Invalid stored timestamps are
reported explicitly.

GET /api/projects/<UUID>/export?format=json|md returns the UTF-8 attachment
akva-<UUID>.json|md containing project/history/sources. JSON is the default.
Missing and foreign projects both return HTTP 404. If an owned project's stored
history fails validation, the endpoint returns HTTP 500 with `INTERNAL_ERROR`
and excludes the stored values from the error response.

## Public task intake

`POST /api/intake/draft/` routes supported links by metadata. The signed `draft`
identifies the promotion as `track`, `blog`, `news`, `education` or `other`.
For a null promotion send the user's choice with the draft token. Each generation
step makes one model call. The finished `result` includes the selected promotion
on the brief. GraphQL exposes it as `BriefRevision.promotion`.
`POST /api/intake/` accepts bounded conversations and standalone profile analysis.
Both require CSRF. Completed workspace submissions create a project, brief revision
and conversation, returning their IDs. Stateless proposals use a signed continuation.
The conversation
payload includes the current release. A message on that conversation requires
the current revision ID. See [the intake contract](../docs/intake.md).
