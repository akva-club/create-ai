# Public interfaces

The supported SDL is composed from `contracts/graphql/*.graphql`. TypeScript data
contracts live in `contracts/types/`, exported through `contracts/types.ts`.
Export SDL with `python -m backend.core.api.contract`.

## Operations

Queries: health, projects, project, projectHistory, creatorSearchProgress,
ideaResearchPlan, providerQuota.
Mutations: createProject, saveBrief, setShortlist, setCreatorRate, searchCreators,
verifyAudience, refreshCreatorMetrics, saveOutreachDraft, generateCampaign,
runIdeaResearch, and regroupIdeaResearch. Unimplemented video operations are not
part of the executable or published API.

`DomainError(code, message)` maps to GraphQL errors/extensions/code. All authored
messages are English. HTTP writes retain CSRF protection. Domain edits verify the
session and project ownership; foreign and unknown resources have identical errors.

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

## Creator search progress

`CreatorDiscovery.search` saves `SearchProgress` counters on its RUNNING run after
each stage change: SEARCH, then ENRICH with `candidates`, `profiles` and `enriched`
counts, then REFERENCES. `creatorSearchProgress` returns them with the operation's
charged credits only while the run's operation holds the project lock; otherwise
null. `providerQuota` reads the local credit ledger and never calls the provider.

## Campaign lifecycle

`generateCampaign(projectId: ID!, searchRunId: ID)` uses the project's current
saved brief. With an omitted or null `searchRunId`, the result's `searchRunId` is
null. A supplied search must belong to this project and revision, be complete
and retain its saved evidence. Only shortlisted matches from that search can
receive assignments. Without a recipient, every `planItems[].creatorId`,
`invitationCreatorId` and `invitationBody` is null.

Migration `0007_campaign_optional_search` allows a null search relationship on
new plans and preserves the protected search references on existing runs.
`CampaignService.generate` owns a single persistent operation lock and returns a persisted
`CampaignRun`. Its injected `CopyGenerator` returns a typed `GenerationResult` or
raises a domain error. No transaction spans model I/O.

A success has status OLLAMA and a validated result. A failure has status FAILED,
no fabricated result, and a public error. The input brief and exact selected sources
remain recorded even if a newer brief is saved during inference.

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

## Public task intake

`POST /api/intake/draft/` builds a track brief in steps of one model call each: it
returns a signed `draft` to continue or the finished `result`. `POST /api/intake/`
accepts bounded alternating conversation messages about a release, or a link that
is not a track. Both require CSRF. Guest
replies include a signed continuation. Authenticated track submissions create a
project, brief revision and conversation, returning their IDs. The conversation
payload includes the current release. A message on that conversation requires
the current revision ID. See [the intake contract](../docs/intake.md).
