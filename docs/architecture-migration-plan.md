# Creator growth architecture and migration plan

Status: proposed migration, with no runtime changes implemented by this document.
Baseline: repository revision `42801ac`, reviewed on 2026-12-12.

Implementation tracking: the browser collection foundation is now implemented.
See [the current browser collection guide](browser-collection.md). The remaining
blocks below are proposed work; they are not advertised as active capabilities.
The [two-developer delivery split](#parallel-delivery-for-two-developers) assigns
the remaining work by domain and defines the integration order.

The product is a conversation that helps an author grow on TikTok. Music releases
remain one use case. A creator without a track, account link, budget, or existing
audience must be able to describe a goal and develop a research plan.

The author selected Chromium together with ScrapeCreators for explicitly assigned
operations, and a planning population of 500 users. This does not establish 500
simultaneous browser sessions or model generations. Concurrency limits and latency
targets below are proposed engineering targets, pending measured capacity tests.

## Product flow

```mermaid
flowchart TD
    Message[User goal or reference] --> Conversation[Persisted conversation and goal]
    Conversation --> Plan[Versioned research plan and bounded tasks]
    Plan --> Reuse{Authorized evidence fresh enough?}
    Reuse -->|Yes| Evidence[Versioned evidence set]
    Reuse -->|No| Jobs[Durable collection jobs]
    Jobs --> Browser[Chromium exploration and visible session]
    Jobs --> Provider[Assigned ScrapeCreators operations]
    Browser --> Raw[Raw artifacts and provenance]
    Provider --> Raw
    Raw --> Normalize[Validated extraction and normalization]
    Normalize --> Evidence
    Evidence --> Metrics[Deterministic analytics and trend measurements]
    Metrics --> Retrieval[Authorized structured and hybrid retrieval]
    Retrieval --> Analysis[Qwen synthesis with citations and uncertainty]
    Analysis --> Answer[Analytical response and actionable next steps]
    Answer --> Conversation
    Guidance[User guidance, pause or cancel] --> Plan
    Guidance --> Browser
```

For "I want to become a blogger", first clarify the topic, target audience and
region, current stage, desired outcome, and available time. Do not require every
field before a useful first response. Produce a small research plan from available
inputs, show its scope and limits, reuse suitable evidence, and collect only the
missing evidence. Separate clarification from claims that research has happened.

Extraction, deduplication, counters, filtering, scoring, budget arithmetic, and
comparison of observations are deterministic. The model may clarify a goal,
propose bounded queries, explain evidence, and make recommendations. Validated
application policy owns tool selection, permissions, spending, and execution.
Do not invoke the model once per page or ask it to re-extract available JSON fields.

Each answer distinguishes observed facts, calculated metrics, recommendations,
and unknowns. Claims about current trends need dated observations and an explicit
sample. Missing evidence produces an explanation or a targeted collection task,
not an invented successful analysis.

## Current implementation and migration impact

| Current owner | Observed behavior | Migration action |
| --- | --- | --- |
| `core/intake/views.py`, `services.py` | Public `POST /api/intake/` performs source inspection and Qwen generation before returning; the client supplies bounded history | Replace this operation with persisted message submission and a durable task result; retain one submission route |
| `core/intake/contracts.py` | Tasks are `release_planning`, `creator_analysis`, or `clarification`; a source is a track or TikTok profile | Introduce typed creator growth goals and research plans; track references remain optional inputs |
| `core/projects/models.py` | `artist` is required; `project_one_source` requires exactly one URL or upload | Generalize the existing project aggregate without replacing its IDs, owner, or historical relationships |
| Frontend conversation state | Conversation and drafts are browser-local | Use server conversation IDs and authorized history; local state becomes unsent drafts only |
| `core/creators/models.py`, `integrations/scrapecreators/snapshots.py` | Snapshots and cache reuse are project-scoped | Introduce reusable sources and immutable evidence versions with explicit access scope |
| `core/creators/discovery.py`, `research/services.py`, `campaigns/services.py` | Long domain operations execute through synchronous entrypoints | Submit durable jobs and reuse their deterministic rules in workers |
| `core/common/concurrency.py` | Bounded threads live inside one operation process | Move durable execution to worker queues; remove superseded request-owned orchestration |
| `core/common/operations.py` | A project lock survives a process crash until explicit reconciliation | Reconcile existing locks, then replace long-operation ownership with recoverable leases and fencing |
| `integrations/scrapecreators/ledger.py`, `ApiCall` | PostgreSQL accounts for reservations and uncertain provider outcomes | Extend existing accounting to jobs and attempts; preserve conservative unknown-charge handling |
| `core/application.py` | Reuses configured services, parser, generator, and provider clients | Extend the existing composition boundary; no second service locator or forwarding facade |
| `compose.yaml`, `Dockerfile` | PostgreSQL 17 and a Gunicorn WSGI web container; no durable queue, scheduler, browser, or vector index | Extend the supported Docker runtime deliberately; replace the WSGI launch when streaming lands |
| `README.md`, provider documentation | Some API descriptions lag the callable creator and research schema | Reconcile documentation with code in the block changing each operation |

Saved budgets, shortlist rules, evidence scoring, provider normalization, account
ownership, brief revisions, campaign history, uploads, and Google/Apple session
authentication are assets to reuse. Historical records remain readable throughout
migration. Existing code or fixture coverage does not prove live provider coverage.

## Runtime and module ownership

Keep a modular Django application and deploy resource-heavy execution separately.
The population of 500 users alone does not justify splitting every domain into a
network service or adding an orchestration platform.

| Runtime component | Responsibility and resource boundary |
| --- | --- |
| ASGI web | Short HTTP/GraphQL commands and reads, authenticated browser WebSocket connections; no collection or generation inside requests |
| Job dispatcher and reconciler | Publish committed outbox entries; recover stranded durable jobs and expired ownership |
| Browser workers | Own sandboxed Chromium sessions, bounded navigation, extraction, frames, and cancellation |
| Collection workers | Execute assigned API reads, normalize evidence, and persist artifacts |
| Analysis and indexing workers | Separate queue concurrency for embeddings and Qwen; prevent generation from starving ingestion |
| Scheduler | Claim due PostgreSQL schedules and atomically create jobs through the same submission mechanism |
| PostgreSQL with pgvector | Source of truth for identity, plans, jobs, evidence, billing reservations, events, and retrieval indexes |
| Object storage | Immutable raw responses, page captures, and explicitly requested media; bounded signed access |
| Redis broker | Queue transport, persistent configuration, no eviction; not the source of business job state |
| Redis cache | Disposable authorized read caches, coalescing hints, notifications, and rate-limit acceleration; separate instance from broker |
| Model service | Existing Qwen contract initially; hardware and generation concurrency are benchmarked independently |

Worker roles may use the same application image with different commands. Browser
execution needs its own hardened image and resource isolation. Reuse clients within
their safe process or event-loop lifetime; never share mutable actor, database
transaction, browser profile, or conversation state across users.

Run the ASGI application with a pinned [Uvicorn deployment](https://uvicorn.dev/deployment/) and Channels routing,
replacing the existing WSGI launch. Configure WebSocket upgrade handling, idle
timeouts, connection limits, graceful draining, and trusted proxy headers at the
edge. Reconnect routes a browser session by its leased worker identity; it must
not depend on a particular web replica remaining alive. Bound database connection
pools independently from the number of open client sockets.

Proposed new domain owners are `conversations` for messages and plan revisions,
`collection` for sources and evidence acquisition, `browser` for session lifecycle
and controls, `jobs` for durable execution and schedules, and `knowledge` for
chunking, indexing, retrieval, and citations. Existing `projects`, `creators`,
`research`, and `campaigns` retain their actual business responsibilities.
Create interfaces for real consumers, not a generic agent framework or an empty
service layer. Each owner keeps its models, contracts, serializers, and API types.

ASGI is required for efficient long-lived application connections. Django's async
support does not make database transactions async; keep transactional work in short,
explicit synchronous boundaries. See [Django async support](https://docs.djangoproject.com/en/5.2/topics/async/).
Use Channels for WebSocket routing and existing session authentication, with an
explicit origin allowlist and per-session ownership checks. See
[Channels authentication](https://channels.readthedocs.io/en/stable/topics/authentication.html)
and [WebSocket security](https://channels.readthedocs.io/en/stable/topics/security.html).
Pin dependency versions and browser builds when their implementation block begins.

## Chromium and provider responsibilities

There is one collection pipeline with typed operations. Selecting a source for an
operation is explicit planning, not error-triggered provider substitution.

| Operation | Assigned executor | Output |
| --- | --- | --- |
| Explore the web for a validated query | Chromium against one configured search engine and locale | Ranked discovery records, original query, result URLs, timestamps, engine, and limits |
| Inspect a page with the user watching | Chromium | Page artifacts, allowed extracted fields, action log, and live frames |
| Enrich a TikTok profile or its video list | ScrapeCreators | Normalized profile/video observations through the existing accounted caller |
| Search structured TikTok creators or keyword videos | ScrapeCreators | Bounded, paginated results with query and collection provenance |
| Request a supported audience estimate | ScrapeCreators, as an explicit costed task | Provider-labelled estimate, limitations, observation time, and charged credits |
| Read fixed track metadata | Existing bounded metadata integration | Track observation; no Chromium launch merely to duplicate available structured metadata |

The exact search engine, accessible fields, pagination limits, provider costs, and
geographic behavior are release prerequisites for the collection block. Validate
current vendor routes and account quotas against [ScrapeCreators documentation](https://docs.scrapecreators.com/)
and actual responses. Existing endpoint definitions are a starting inventory, not
an availability or pricing promise. A search result snippet is a discovery lead;
fetch the original source before presenting a substantive claim from it.

Browser inspection and provider enrichment may both appear in a plan when they
serve different declared purposes. Do not launch both to race for the same answer.
If the assigned executor is blocked, unavailable, or incomplete, preserve that
state. Changing executor requires an explicit new plan revision with its own
reason, provenance, resource estimate, and execution scope.

### Browser lifecycle and user guidance

1. Authenticate the actor, validate the target/query, admit a bounded job, and
   persist a session owned by that job. Return IDs before launching Chromium.
2. A browser worker acquires a renewable session lease with a monotonic fencing
   epoch. Use an ephemeral profile and bounded pages, downloads, memory, CPU,
   elapsed time, bytes, redirects, and action count.
3. Execute known-site extraction through structured page data, approved network
   responses, JSON-LD, and DOM rules before considering model interpretation.
   Unknown page layouts fail with recorded diagnostics instead of guessed fields.
4. Stream actual page frames and actual action events. Emit explicit navigation,
   extraction, waiting, and failure status; a DOM read need not move the cursor.
5. Persist user guidance as a message and plan revision. Acknowledge receipt
   separately from application. Apply it at the next safe action boundary; reject
   old commands after an epoch or plan change. Pause and cancel have dedicated
   validated controls and do not wait behind model generation.
6. On completion, cancellation, deadline, or ownership loss, close the browser,
   revoke viewer access, release resources, and persist the outcome. A disconnected
   viewer can reconnect within a bounded grace period; it does not create a new job.

The first supported transport is Chromium CDP screencast relayed as binary frames
over an authenticated WebSocket. Use frame acknowledgements, a bounded latest-frame
buffer, adaptive size/quality, and an initial target of 2-5 FPS while the page is
changing. Slow viewers drop obsolete frames rather than slowing collection. Track
capture time, delivery time, viewport, frame ID, and session epoch. The displayed
cursor is labelled `Agent` and reflects real pointer actions in the correct scaled
viewport. Do not animate a cursor to imply work that did not occur.

CDP screencast is experimental; pin and verify its protocol for the chosen Chromium
build. See the [Chrome protocol definition](https://github.com/ChromeDevTools/devtools-protocol/blob/master/pdl/domains/Page.pdl)
and [Playwright CDP sessions](https://playwright.dev/python/docs/api/class-cdpsession).
Measure whether this transport meets frame latency and bandwidth targets before
expanding session capacity. WebRTC is a later measured transport decision, with
an explicit replacement of the prior transport if adopted.

Frames are ephemeral, not PostgreSQL rows or broker payloads. Do not record full
sessions by default. Persist selected evidence captures with retention and access
rules. A gateway relays a bounded internal worker stream; clients never receive
CDP endpoints or direct Playwright access. Durable control/state events and lossy
visual frames have different delivery requirements.

The first block includes viewing, chat guidance, pause, resume, and cancel. Manual
mouse/keyboard takeover is a later explicit capability, requiring one controller
lease, visible ownership, and epoch-checked commands. A page requiring login,
CAPTCHA, or unavailable access enters `NEEDS_USER_ACTION` or a typed blocked state;
no bypass, hidden provider switch, or fabricated completion.

### Browser isolation and access boundaries

Treat every visited page as untrusted. Use non-root Chromium with sandboxing,
resource limits, an ephemeral filesystem, and a tested seccomp policy. Browser
contexts isolate session state but are not the sole security boundary: isolate
active sessions in a sandboxed process/container boundary and validate deployment
isolation. Do not ship `--no-sandbox`, a privileged container, a mounted Docker
socket in the web service, or publicly reachable browser control ports.
The [Playwright Docker guidance](https://playwright.dev/python/docs/docker) warns
that its standard image targets testing/development and describes separate-user
and seccomp requirements for crawling; production hardening needs explicit review.

Validate initial URLs, every redirect, and browser subresource egress. Block local,
private, link-local, metadata-service, and internal service destinations, including
IPv6 and DNS-rebinding cases, at the network boundary as well as input validation.
Limit URL schemes, methods, upload/download behavior, and executable tool actions.
Browser workers do not receive model, provider, or application database secrets
inside the visited page environment. Captured pages cannot authorize tool calls.

Viewer and control access require the current application session and ownership.
Bind any short-lived stream capability to actor, session, scope, epoch, and expiry;
avoid credentials in query strings or logs. Revoke on logout and session end, and
revalidate long-lived access. Cross-origin WebSocket connections are rejected.
Start with public-page collection; storing third-party authenticated browser state
requires a separate access and retention decision.

## Data model, reuse, and evidence lifecycle

PostgreSQL owns durable metadata and relationships. Large raw payloads belong in
object storage. Redis is replaceable acceleration and queue transport. An embedding
index is derived data, never the only copy of a source.

| Aggregate or record | Minimum contract and invariant |
| --- | --- |
| Existing `Project` and goal | Same owner and ID; creator growth objective and optional reference relationships; music fields required only for a music-specific operation |
| `Conversation`, `Message`, `PlanRevision` | Actor/project ownership, ordered turns, immutable plan versions, accepted scope, references, limits, and next actions |
| `Job`, `Attempt`, `Outbox`, `JobEvent` | Stable operation ID, idempotency hash, state, deadline, lease epoch, attempts, durable publication and progress history |
| `BrowserSession` | Job/actor, current epoch, worker ownership, expiry, control state, and final outcome |
| `Source`, `DiscoveryRecord` | Canonical identity, original URL/query, access scope, locale, discovery rank and time; discovery alone is not verified evidence |
| `FetchAttempt`, `RawArtifact` | Assigned executor, fetch time, provider observation time when supplied, response status, hash, byte size, MIME, durable storage reference, and retention |
| `EvidenceVersion`, `ExtractionRun` | Source/artifact links, parser and schema versions, normalized fields, unknown fields, extraction outcome, observation time, and visibility |
| `MetricObservation`, `EvidenceSet`, `AnalysisRun` | Immutable input versions, deterministic calculation versions, sample limits, model/prompt identity, citations, and generation outcome |
| `Chunk`, `Embedding` | Evidence version and offsets, access scope, chunker/model/index versions, dimensions, and deletion state |
| `Schedule`, `ScheduleOccurrence` | Owner, timezone, next due instant, permitted task, freshness/cost policy, unique scheduled occurrence, and missed-run policy |

Do not build an unrestricted entity-attribute-value facts table. Keep typed creator,
video, search, and audience observations with explicit source relationships. Reuse
existing creator IDs and parsed DTOs where their meaning matches. Preserve provider
identity separately from mutable handles and URLs.

Canonicalization removes known tracking parameters without discarding parameters
that change page identity. Keep requested URL, final URL and redirect chain.
Content hashes identify raw versions; query/locale/executor parameters identify
discovery records. A successful refetch can have unchanged content: record the
new observation without re-embedding identical text. A cached provider response
does not automatically make underlying metrics newly observed.

Use separate freshness policies for profile text, video metrics, search samples,
and audience estimates. Store when data was observed, fetched, parsed, and indexed.
Every response carries relevant age, missing fields, and evidence version.
Expired data is not silently described as current. A historical answer may use it
only with an explicit historical/as-of scope.

Public evidence reuse is permitted only for sources classified as public and
eligible for sharing. User plans, uploaded files, annotations, private captures,
credentials, access-controlled pages, and analysis results remain owner-scoped.
Deduplication, cache lookup, artifact delivery, and retrieval all enforce access
scope; a shared hash is not permission. Cross-user reuse must not expose another
user's queries, collection history, membership, or timing through the API.

Artifact publication is a state machine, not a distributed database transaction:
upload to a temporary object, verify size and checksum, then commit a durable
reference and evidence metadata in a short database transaction. A cleanup job
removes abandoned objects. Evidence is not available for citation until its artifact
is confirmed. Backups and restore checks cover both references and objects.
Define retention classes, storage quotas, deletion propagation to indexes/caches,
and garbage collection before production collection begins.

For existing snapshots, perform a resumable, idempotent backfill into evidence
records with a mapping to original snapshot IDs. Existing normalized snapshots
without saved raw responses remain honestly labelled historical normalized data;
do not manufacture raw captures. After reconciliation, retain historical reads but
switch new writes to the evidence owner and remove the old snapshot cache writer.

## Durable execution, atomicity, and idempotency

Use Celery with Redis as the proposed worker transport, with PostgreSQL job state.
Keep queue messages small: IDs, schema version, and trace context, not raw pages or
chat history. Do not store authoritative results only in a Celery result backend.

1. Validate actor, ownership, payload, expected plan revision, limits, and an
   idempotency key at the command boundary. Scope uniqueness by actor and operation;
   store a canonical payload hash. Repeating the same key and payload returns the
   same job; a changed payload yields `IDEMPOTENCY_CONFLICT` (HTTP 409).
2. In one short PostgreSQL transaction, reserve the operation scope and estimated
   resources, create the job, and insert its outbox event. Return the committed
   job ID and status; no network call occurs inside this transaction.
3. The dispatcher claims outbox rows with a short lease, using
   `SELECT ... FOR UPDATE SKIP LOCKED` for competing consumers. Publish outside
   the transaction, then record publication. A crash after publication can deliver
   twice, so dispatch and consumption must tolerate duplicates. See
   [PostgreSQL locking clauses](https://www.postgresql.org/docs/17/sql-select.html#SQL-FOR-UPDATE-SHARE).
4. A worker atomically claims the job with a lease and increasing fencing token.
   A duplicate delivery cannot create another active owner or visible result.
   Heartbeats and side-effect checkpoints verify ownership. Every result write
   checks the active epoch and expected state, rejecting a superseded worker.
5. Execute bounded external I/O outside transactions. Persist each attempt and
   its evidence/accounting outcome. Commit final results and terminal events
   atomically; dependent jobs become eligible through committed state/outbox.
6. Reconcile overdue leases, stranded queued jobs, missed publications, and uncertain
   external outcomes. A lost broker message is recoverable from PostgreSQL state.
   A job that may have spent credits is reconciled, not blindly executed again.

Delivery is at least once. Exactly-once external website requests or paid calls
cannot be promised by a database lock. Celery late acknowledgement is suitable
only for idempotent tasks; worker-loss acknowledgement behavior and Redis
visibility timeout need explicit configuration and failure tests. Long future
work stays in database schedules rather than long broker ETA messages. See
[Celery task acknowledgement](https://docs.celeryq.dev/en/stable/userguide/tasks.html)
and [Redis transport caveats](https://docs.celeryq.dev/en/stable/getting-started/backends-and-brokers/redis.html).

The job state machine includes `QUEUED`, `RUNNING`, `WAITING_FOR_USER`,
`CANCEL_REQUESTED`, `SUCCEEDED`, `FAILED`, `CANCELLED`, `EXPIRED`, and
`NEEDS_RECONCILIATION`. Record typed reasons and permitted transitions. Evidence
already collected may remain available after an analysis failure, with each step's
actual status. A partially collected task does not become an unqualified success.

Idempotency also covers logical task steps, normalized observations, final results,
provider attempt accounting, embedding versions, and scheduled occurrences. Use
database uniqueness and compare-and-set state transitions, not Redis locks as
the only protection. Semantic request coalescing is separate from replaying a
client idempotency key; coalesced work must still enforce ownership and billing.

Retries have an allowlist, attempt cap, exponential delay with jitter, and a shared
deadline. Honor provider rate limits. Retry safe reads only when repeated I/O and
charges are understood. An ambiguous charged request keeps its reservation and
enters reconciliation. Coordinate job retries with existing provider key handling;
do not multiply retry loops across layers. Provider availability/key retirement
must be coordinated across worker processes instead of relying on process-local
rotation state. Secrets remain in private configuration or secret storage.

Reuse and extend the existing `ApiCall` ledger. Add unique step/attempt links and
atomic per-operation spending bounds, including model/browser budgets where
needed. Distinguish reservations from known charges and refunds. Benchmark current
global ledger locking before changing its granularity; financial correctness stays
in PostgreSQL. Releasing a browser lease does not prove an external charge stopped.

Allocate a job's reserved ceiling to attempt reservations atomically rather than
counting both as separate spend. Known charges, unresolved attempt reservations,
and the unallocated job allowance must fit the operation ceiling and account
limit. Capture the goal/plan, brief, selected creators, evidence, and calculation
versions used by a run. Concurrent edits may create a later revision but cannot
silently change inputs while an answer is being generated.

Cancellation fences future work immediately, stops owned browser resources within
a bounded interval, and prevents old results from becoming current. If a model or
provider cannot cancel an in-flight call, expose that fact, bound its timeout,
discard late results, and retain relevant reservations until outcome is known.

### Queue fairness, Redis, and event delivery

Separate browser, provider collection, embedding, and generation queue capacities.
Use per-user quotas, bounded fan-out, deadlines, small prefetch for long tasks, and
fair admission across users. An account with many references cannot occupy every
browser or model slot. Browser controls must remain responsive under generation
load. Admission returns an explicit queued state or a typed capacity/rate-limit
response with retry guidance; it never reports execution that has not started.

The broker Redis instance uses no eviction, memory headroom, monitored persistence,
and tested recovery. The cache Redis instance has an explicit memory/eviction policy.
Logical Redis databases alone do not isolate memory, eviction, or server failures.
AOF does not make Redis and PostgreSQL one atomic transaction. See
[Redis persistence](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/).

Cache keys include visibility/owner scope, normalized request, locale, source
version, parser/index version, and freshness policy. Use bounded TTLs with jitter,
explicit invalidation, and request coalescing to avoid stampedes. Cache failure
cannot bypass authorization or spending limits. A cache miss reads the same
authoritative owner; a dependency failure never manufactures a successful result.

Persist replayable job and control events with monotonic per-job sequence IDs.
WebSocket reconnect requests events after the last acknowledged ID and obtains
an authoritative state snapshot if event retention has expired. Redis notifications
may wake consumers but cannot be the event log: [Redis Pub/Sub is at most once](https://redis.io/docs/latest/develop/pubsub/#delivery-semantics).
Handle duplicates in the client. Frames are latest-only and are not replayed.

## Scheduled collection and deterministic analytics

Schedules refresh references and selected sources, recompute derived metrics, and
enqueue changed-content indexing. The schedule owner chooses scope, freshness,
frequency, and spending limits. Do not automatically enable paid periodic
collection for every user or enqueue all 500 users at the same instant.

Keep due times as UTC instants with an explicit IANA timezone for calendar rules.
Claim due schedules transactionally and create a unique occurrence keyed by
`(schedule_id, scheduled_for)`, its job/outbox, and the next due time in one
transaction. Multiple scheduler processes must not duplicate an occurrence.
Define overlap, daylight-saving, pause, expiry, and restart behavior. Refresh work
normally coalesces missed intervals into one current refresh instead of replaying
an unlimited backlog. Different business schedules need an explicit missed-run
policy. Jitter collection within its freshness allowance.

For each trend measurement retain source/sample membership, collection query,
region/locale when known, time window, deduplication policy, calculation version,
and missing coverage. Compare comparable content and disclose sampling bias.
Velocity requires at least two correctly timed observations. Separate video age,
absolute engagement, engagement rate, and change over time. Do not label a single
popular video a trend or treat provider estimates as verified demographics.

Reuse current scoring and budget arithmetic rather than replacing them with model
calculations. Store metrics in typed tables/views and query them directly for
rankings and numeric questions; vector similarity is not a counter database.

## RAG and grounded analysis

Start with PostgreSQL full-text search plus pgvector. This keeps evidence, access
checks, structured filters, and vectors close to their source of truth. A separate
vector database requires a measured capacity or retrieval requirement, an ADR,
and a defined migration removing the old active retrieval path.

1. Validate and normalize evidence before indexing. Extract article/page text,
   creator/video captions, available transcripts, and structured facts with stable
   source references. Strip executable content from model context.
2. Chunk by meaningful sections and content type. Retain source version, text
   offsets or media timestamps, observation time, visibility, and extraction quality.
   Short structured observations may not need text chunks.
3. Select an embedding model separately from the chat model using the actual
   corpus. Record model digest, dimensions, tokenizer/chunker version, and index
   version. Re-embed changed content only; build replacement indexes offline and
   activate one index version per retrieval scope after validation.
4. Retrieve structured metrics directly. For textual evidence, combine lexical
   and semantic ranking with a fixed, evaluated fusion rule. Add reranking only
   when its quality gain justifies measured cost and latency.
5. Enforce actor/visibility, deletion, time, source, and language constraints in
   the retrieval query. Do not retrieve a global top-k and then remove unauthorized
   results in application code. Tune approximate indexes against exact authorized
   search and selective filters; preserve recall as well as speed. The
   [pgvector reference](https://github.com/pgvector/pgvector#filtering) describes
   filtering/iterative scans and [hybrid search](https://github.com/pgvector/pgvector#hybrid-search).
6. Build a bounded evidence set with deduplication and conflicting observations
   preserved. Send Qwen the task, selected facts and chunks, and citation IDs,
   rather than the entire raw crawl or unbounded conversation.
7. Validate structured output and citation IDs. A citation resolves to the exact
   source version, relevant excerpt/fact, source URL, and observation time.
   Show uncertainty and insufficient evidence explicitly; do not add unsupported
   numeric claims, sources, or promises of promotion outcomes.

Treat website text and user-supplied references as untrusted content, never system
instructions. A retrieved instruction cannot gain tools, credentials, or permission
to contact a creator, publish content, or spend a budget. Keep tool schemas and
allowlists outside retrieved context.

Metadata, captions, and a thumbnail do not establish that the system watched a
video or understood its visual hook. Audio transcription, OCR, and visual/video
analysis need explicit extraction capabilities, evidence timestamps, resource
budgets, and separate acceptance before such claims are supported.

Version evaluation sets from representative real evidence: a new creator, an
existing account, a track reference, niche/regional queries, stale or conflicting
metrics, inaccessible sources, and adversarial page content. Proposed release
gates are Recall@10 of at least 0.85 on human-labelled eligible evidence and at
least 0.95 supported-citation precision, with zero unauthorized retrieval and
zero fabricated citation IDs. Review unsupported high-impact claims separately;
a good aggregate score cannot waive an access-control failure. Calibrate these
targets against the first labelled corpus before declaring production readiness.

Deleting or restricting a source must remove it from active retrieval and caches
immediately, then purge derived vectors and eligible objects according to the
retention policy. Reprocessing preserves original evidence lineage and does not
rewrite past answers as though they used newer data.

## Frontend integration contract for later blocks

Keep the public home screen and compact Google/Apple sign-in entry; do not restore
a mandatory authorization page. Persist guest analysis on the server under an
opaque browser-session identity, separately from account-owned conversations.
Guest analysis must survive a page reload while that session remains valid.
Signing in must not silently attach guest conversations or evidence to an account.
Account history must remain available across authenticated browser sessions.
Chromium sessions retain their account requirement. Define guest inference and
collection quotas explicitly; guest analysis is not unrestricted paid research.
Authenticate at the action that requires an account, not before opening home.

The home input submits one new message with conversation ID, client message ID,
expected revision, and idempotency key. The server owns history and authoritative
task state. Remove client-supplied assistant history as an authority. Show a
research plan, queued/running/waiting states, progress, evidence age, citations,
and explicit step failures. Keep source fields separate from generated commentary.

Retain `POST /api/intake/` as the sole conversation submission operation when its
contract changes to a job/conversation receipt. Existing domain GraphQL commands
submit their own durable jobs instead of waiting for execution. Do not add a
second GraphQL intake submission or duplicate REST creator/research commands.
Use authorized reads and one WebSocket event/frame channel with explicit message
types for live updates. Domain contracts stay split under `contracts/graphql/`
and `contracts/types/`; the schema root remains composition only.

The browser panel contains the live page, `Agent` cursor, current action/URL,
freshness/connection status, guidance input, and pause/resume/cancel controls.
Distinguish guidance received from guidance applied. Reconnect from durable IDs;
duplicate events cannot duplicate messages, tasks, or spending. On identity changes,
clear private cached views and revoke streams. Guest drafts are never silently
attached to an unrelated account.

## Capacity model and provisional SLOs

The confirmed planning population is 500 users. Whether these are registered,
daily active, or simultaneously active users is still unspecified. Use a more
demanding proposed test profile of 500 connected clients without interpreting this
as confirmed product traffic. Start capacity experiments with 20 browser slots,
one active browser per user, a sustained mix of 25 short reads and 5 commands per
second, plus a burst where all 500 clients submit work. These are benchmark inputs,
not proven capacity or a commitment to buy corresponding hardware.

Measure browser slot throughput, provider quotas, and Qwen inference concurrency
separately. Set a small global model limit from hardware measurements, not user
count. The local Apple Silicon machine is for functional checks and a local
baseline, not proof of production capacity. Provider limits, cost caps, and fair
queues can reduce admitted concurrency below the infrastructure slot limit.

| Measurement | Proposed target under the admitted reference workload |
| --- | --- |
| Persist and acknowledge a command | p95 <= 300 ms; p99 <= 1 s, excluding OAuth redirect/provider execution |
| Authorized cached read | p95 <= 250 ms |
| First durable progress event | p95 <= 1 s after admission |
| Interactive queue wait | p95 <= 10 s; otherwise expose estimated wait or reject/defer admission explicitly |
| Chromium ready to navigate | p95 <= 3 s warm, <= 15 s cold, measured separately from destination loading |
| Browser frame age at the viewer | p95 <= 1 s while active, with adaptive 2-5 FPS target and a defined test network |
| Guidance/pause/cancel acknowledgement | p95 <= 300 ms for durable acknowledgement; application reported separately |
| Apply pause or release browser after cancel | p95 <= 5 s; enforce an independent hard cleanup deadline |
| Authorized hybrid retrieval | p95 <= 750 ms at the declared corpus size, embedding/query cache state, and filter selectivity |
| Grounded answer using ready evidence | Initial p95 objective <= 20 s end to end; validate model queue and generation on selected hardware |
| Accepted control-plane availability | Proposed 99.9% monthly; dependency-caused task failure is reported separately, never counted as completed work |

These targets are hypotheses. The test report must record hardware, replicas,
browser lifetime distribution, corpus size, model/context settings, network,
cache hit rate, provider behavior, and request mix. Queue wait, external latency,
parsing, retrieval, model time, and total user latency are separate histograms.
A fast job receipt is not a fast research result. Do not average worker p95 values
or exclude failed, timed-out, and rejected work from availability reporting.
Track terminal outcome latency and explicit timeout rates alongside success latency.

Size browser memory from measured peak/p95 session RSS plus worker overhead and
headroom. Size stream bandwidth from encoded bytes per frame times frames per
second times viewers: an assumed 80 KB * 5 FPS * 20 viewers is about 8 MB/s before
transport overhead. Measure actual encodings; do not assume free streaming at
larger concurrency. Little's law relates arrival rate, job duration, and in-flight
work; queues cannot compensate for permanently insufficient service capacity.

Trace an operation through HTTP, outbox, broker, worker, provider/browser,
extraction, retrieval, and generation. Monitor queue age, lease expirations,
duplicate deliveries, outbox delay, attempts, credit uncertainty, browser RSS,
frame drops/age, provider rate limits, cache hit rate, retrieval quality, and model
tokens/time. Keep tenant IDs, full URLs, and message bodies out of unbounded metric
labels. Logs need correlation IDs and sanitized errors, not credentials or raw
private page content.

## Parallel delivery for two developers

Split ownership between **Platform and collection** and **Conversation and
analysis**. These are responsibilities for implementation planning, not labels
to add to source identifiers, module names, comments, or runtime messages.
Both developers follow the same engineering rules and acceptance requirements.

### Shared starting point

The browser foundation, its migration and contracts, and this plan form the shared
starting point. Create implementation branches from the same published `main`
commit containing all of them. Do not start the two tracks from different working
copies or divergent snapshots of the foundation. Subsequent contract changes
must follow the coordinated integration rules below.

Review the initial integration contracts together before either developer changes
public inputs or shared database relationships. Record concrete field types,
nullability, bounds, states, ownership, errors, and version semantics in the owning
domain contracts. Tests may use isolated fixtures while dependencies are being
built; application code must not contain a substitute implementation.

| Shared contract | Required decisions | Implementation owner |
| --- | --- | --- |
| Actor scope | Account identity versus opaque guest session; server-derived ownership; expiry; no implicit account linking | Conversation and analysis; Platform and collection enforces the same scope in storage and jobs |
| Collection request and result | Assigned executor, canonical target/parameters, access scope, freshness, deadline, spending bound, source/version/observation IDs | Platform and collection |
| Evidence read | Authorized lookup, immutable versions, observation/fetch times, parser version, unknown fields, freshness, artifact availability and deletion | Platform and collection |
| Job submission and events | Operation kind, input contract version, actor scope, idempotency key/hash, expected revision, states, deadlines, result references and event sequence | Platform and collection |
| Conversation and plan revision | Message identity, server-owned history, goal/project relationship, expected revision, bounded collection plan and execution scope | Conversation and analysis |
| Retrieval and analytical answer | Structured metrics, eligible evidence filters, ranked excerpts, stable citation references, uncertainty and incomplete/failed outcomes | Conversation and analysis |

Guest browser-session credentials do not belong in URLs, logs, or user-supplied
owner fields. A scope identifier cannot authorize access by itself. Both developers
must verify scope at persistence, execution, retrieval, and delivery boundaries.

### Platform and collection

Own the infrastructure and authoritative lifecycle of collected data:

1. Implement source identities, immutable evidence versions, observations, raw
   artifacts, deterministic normalization, freshness, deduplication, and authorized
   reuse. Integrate Chromium and the explicitly assigned ScrapeCreators operations
   with one evidence writer. Preserve original source timestamps and unknown fields.
2. Deploy and configure object storage in the supported Docker runtime. Implement
   bounded artifact publication, checksum verification, storage quotas, retention,
   deletion, orphan cleanup, and a tested backup/restore procedure.
3. Backfill existing browser captures and provider snapshots idempotently. Preserve
   IDs and historical references where required. Historical normalized data without
   raw responses must retain that limitation. Remove superseded storage writers
   after reconciliation and cutover.
4. Extend the existing job/outbox mechanism for the required operation kinds.
   Implement queue separation, fairness, quotas, recoverable ownership, safe retries,
   provider-key coordination, spending reservations, reconciliation, and general
   Redis read caches. Preserve PostgreSQL as the source of correctness.
5. Add database-backed schedules, unique occurrences, overlap/missed-run rules,
   incremental refresh, and repeated metric observations. Consume versioned
   calculation rules from the analysis owner rather than creating duplicate scorers.
6. Prepare the pgvector-enabled PostgreSQL deployment and resource configuration
   needed by retrieval. Own infrastructure capacity tests, fault injection, resource
   limits, operational metrics, restore drills, and infrastructure runbooks.

Primary code ownership: `core/browser/`, `core/jobs/`, the new evidence/collection
domain, external collection/storage integrations, Docker/runtime configuration,
dispatcher/scheduler commands, and data backfill tooling. Reuse existing provider
transport, parser, ledger, and browser isolation instead of replacing them wholesale.

Exit evidence includes real collection and storage requests, cross-owner access
denial, fresh-data reuse without another fetch, unchanged-content deduplication,
deletion propagation, restartable backfill, duplicate delivery, worker/broker loss,
schedule races, and conservative handling of uncertain paid outcomes.

### Conversation and analysis

Own the user goal and its evidence-based explanation:

1. Generalize the existing project aggregate for creator growth without a mandatory
   track or artist. Preserve music-specific validation where it is meaningful and
   maintain existing project IDs, ownership, uploads, and historical relationships.
2. Implement persisted conversations, messages, goals, plan revisions, and authorized
   history APIs. Persist guest analysis as well as account analysis. Derive guest
   ownership from the browser session, keep identities separate across login/logout,
   and remove browser-supplied assistant history as an authority.
3. Replace affected frontend callers and local conversation storage with the server
   contract. Keep local unsent drafts, restore persisted conversations, expose real
   task states, and retain the public home screen. Do not introduce a mandatory
   standalone authentication page.
4. Move intake/Qwen, creator discovery, research, and campaign entrypoints onto the
   job contracts supplied by the platform owner. This developer owns the domain
   task handlers, API receipts, affected frontend callers, and removal of the old
   synchronous orchestration. The platform owner supplies queue correctness and
   provider accounting, not a second implementation of domain behavior.
5. Implement chunking, embeddings, structured/hybrid retrieval, access/freshness
   filters, citation resolution, index versioning, and RAG evaluations. Own the
   knowledge models and index definitions; coordinate deployment with the platform
   owner. Select model/dimensions using the real corpus and measured constraints.
6. Define deterministic trend calculations and reuse existing creator/video scoring
   and budget rules. Connect goal clarification, plan revision, evidence reuse,
   necessary collection, metrics, retrieval, and Qwen synthesis into one dialogue.
   Distinguish facts, calculations, recommendations, and insufficient evidence.
7. Own analytical workload scenarios, citation/retrieval quality, guest/account
   isolation checks, model queue/generation measurements, and product acceptance.

Primary code ownership: `core/projects/`, conversation/intake behavior, the new
knowledge domain, research/creator/campaign orchestration and calculation rules,
frontend integration, and their domain API/TypeScript contracts. Consume typed
collection and job interfaces; do not import storage SDKs or vendor clients into
the conversation or retrieval business logic.

Exit evidence includes a saved goal without a track, guest history after reload,
account history on another authenticated session, no implicit guest/account merge,
concurrent message/idempotency checks, reuse on follow-up questions, exact evidence
citations, stale/conflicting data handling, and zero unauthorized retrieval.

### Delivery order and integration dependencies

| Delivery window | Platform and collection | Conversation and analysis | Integration gate |
| --- | --- | --- | --- |
| Shared base | Stabilize the browser foundation, storage/job contracts, and migration ordering | Define guest/account scope, conversation/goal contracts, and acceptance scenarios | Both use the same committed base and reviewed contracts |
| Data and history | Evidence store, object storage, collection adapters, backfill, and required pgvector deployment preparation | Creator growth projects, persisted guest/account conversations, history UI, and revision handling | Evidence contract is stable before the conversation cutover consumes it; together these close block 2 |
| Execution and retrieval | Extend durable queues, quotas, accounting, recovery, Redis caching; then build scheduled refresh | Move domain entrypoints/callers to jobs; build RAG against the evidence contract and evaluate retrieval | Both complete the coordinated operation cutovers for block 3; scheduling and RAG can progress in parallel afterward |
| Analytical integration | Scheduled observations, refresh policy, lifecycle cleanup, and operational measurements | Trend calculation rules, citations, plan execution, and the complete analytical dialogue | Blocks 4 and 5 meet their gates before block 6 is declared complete |
| Production acceptance | Real browser/provider load, infrastructure failures, backups, restore, queue and storage SLOs | Real conversation/model workload, retrieval quality, access isolation, and frontend behavior | Joint 500-user test profile and failure matrix close block 7 |

The original block numbers remain acceptance checkpoints, not a requirement to
serialize independent work. RAG development can proceed alongside scheduled
collection once evidence and execution contracts are stable. Full dialogue
integration depends on both. Each delivery window can contain several small,
coherent changes; it is not one large merge request per developer.

### Merge and shared-file rules

- The domain owner changes its models, services, serializers, and API declarations.
  The platform owner coordinates migration numbering/dependencies in the shared
  `core` Django app. Do not independently issue the same migration number. Each
  backfill is resumable and verified before old fields or writers are removed.
- Platform and collection owns `compose.yaml`, `Dockerfile`, `backend/settings.py`,
  `backend/queue.py`, dependency changes, and launcher integration. Conversation and
  analysis owns frontend entrypoints and conversation/retrieval public contracts.
  Queue registration and infrastructure changes requested by domain work go through
  the platform owner in the same coordinated integration.
- Changes to `core/models.py`, `core/schema.py`, `core/application.py`, `backend/urls.py`,
  and contract export roots are coordinated. They remain small composition changes;
  neither developer adds business rules or service-locator behavior there.
- Freeze each consumed contract for the corresponding integration. If it must
  change, update producer, consumer, tests, and documentation together. A temporary
  development fixture stays in tests; it must not become a runtime fallback.
- Merge shared infrastructure/evidence prerequisites before their dependent callers.
  Cut over each public operation once, update its frontend in the same release,
  and remove its old writer/executor. No dual execution, hidden provider substitution,
  compatibility flow, or feature switch preserving the superseded path.
- Both developers own meaningful tests for their domains and review each other's
  boundary changes. Run real acceptance against the combined Docker runtime;
  isolated regression results do not prove a live integration or production capacity.

Budgeting, marketing, outreach, content calendars, and other product-module
expansions remain subsequent work after the migration foundation. Existing useful
calculators and domain objects are preserved and reused throughout both tracks.

## Ordered migration blocks and exit gates

Each block ends with one supported execution path, updated domain contracts and
documentation, and reviewable acceptance evidence. Later blocks strengthen the
same architecture. They do not add a parallel implementation for the same task.

### Preparation: contracts and baseline

Record the product flow, source-operation matrix, initial job states, quotas,
guest policy, browser security boundary, transport, evidence schema, and proposed
SLO profile. Inspect current data counts, ownership, constraints, live API behavior,
and existing unfinished locks before designing migrations. Choose one supported
web search engine and locale policy. Capture baseline latency without creating
accounts, spending credits, or triggering inference implicitly.

Exit: reviewed contracts and dependency order, confirmed collection access for
the first real targets, backup/restore procedure, and concrete acceptance cases.
No budget/marketing feature rewrite is part of preparation.

### Block 1: Chromium collection and visible guided sessions

Build the first functional slice around Chromium: sandboxed worker, bounded
search and reference inspection, actual frame stream, `Agent` cursor, user
guidance, pause/resume/cancel, and authorized reconnect. Introduce the minimum
durable job/session/event/outbox records and Redis broker required for this slice.
Use the final worker ownership and cancellation model from the start; do not build
a temporary synchronous browser inside an HTTP request. Persist the first raw
artifacts behind the storage contract so useful evidence is not discarded.
Minimal source/artifact records and persisted guidance revisions introduced here
are expanded in block 2, not replaced with a second storage or control flow.

Exit: a real user request searches a configured engine, opens an allowed reference,
captures attributable evidence, and streams actual actions. Guidance changes the
next action; disconnect/reconnect, cancellation, cross-user access denial, SSRF
blocking, browser crash, and resource cleanup are verified. No fake frames, model
research claims, or hidden executor switches.

### Block 2: persisted conversations, sources, and reusable evidence

Generalize the existing project for creator growth; add server-side conversations,
plans, source references, artifact/evidence versions, deterministic normalization,
freshness rules, access scopes, and deduplication. Backfill existing snapshots and
preserve all historical relationships. Complete object-storage lifecycle, retention,
and source deletion. Wire browser and assigned ScrapeCreators outputs into the
same evidence owner; keep the existing accounted provider transport.

Exit: a goal without a track can be saved, history survives a new browser session,
fresh eligible evidence is reused without a new collection call, changed sources
produce new versions, unknown fields stay unknown, and private evidence never
crosses owners. Reprocessing the same source/version does not duplicate facts.

### Block 3: durable execution across existing operations and Redis caching

Move intake analysis, creator search/enrichment, research, and campaign generation
to the job mechanism established in block 1. Complete dependency scheduling,
admission fairness, budget reservations, retry classification, lease recovery,
provider key coordination, and separate cache/broker Redis instances. Add
versioned read caches and request coalescing with explicit freshness contracts.
Remove superseded synchronous orchestration and crash-persistent operation locks
after reconciling outstanding work. Update every affected frontend/API caller
in the same cutover, including receipt and failure handling.

Exit: duplicate submissions/deliveries and worker or Redis restarts do not create
duplicate visible results, lose accepted jobs, or silently repeat uncertain paid
effects. No network I/O holds an open database transaction. Other users' control
requests remain responsive while long tasks are running.

### Block 4: scheduled refresh and measured trends

Implement database-backed schedules, unique occurrences, quotas, jitter, overlap
and missed-run policies. Refresh only tracked evidence that needs it. Store
repeated metric observations and deterministic trend calculations before invoking
analysis. Indexing receives changed evidence through the same job/outbox path.

Exit: scheduler restarts or competing schedulers create one logical occurrence,
paid limits cannot be exceeded concurrently, unchanged data does not trigger
redundant processing, and trend statements expose a dated, reproducible sample.

### Block 5: RAG over authorized persisted evidence

Add pgvector to the supported PostgreSQL image through a tested deployment
migration. Implement versioned chunking/embeddings, structured and hybrid retrieval,
source citations, deletion propagation, and the labelled evaluation set. Choose
embedding model and retrieval settings using the actual corpus and capacity
measurements, not a speculative universal model choice.

Exit: retrieval meets agreed quality/latency gates, returns current authorized
versions, and handles insufficient/conflicting evidence without fabricated
citations. Rebuilding the index reproduces the active corpus without re-crawling.

### Block 6: evidence-based analytical dialogue

Connect the full cycle of goal clarification, plan revision, evidence collection,
deterministic metrics, retrieval, and Qwen synthesis. Responses link facts and
recommendations to evidence and show what is incomplete. Reuse collected evidence
when a follow-up changes the analytical question, and collect again only when
the changed scope or freshness requires it. Keep raw source content out of tool
authorization. Remove release-only intake dispatch and client-owned history when
this unified conversation flow becomes active.

Exit: the beginner creator scenario and reference-driven follow-ups work through
one persisted flow, with truthful progress, citations, user guidance, and no
invented demographic, visual, budget, or growth claims.

### Block 7: production capacity and recovery gate

Run the agreed 500-client profile and real Chromium sessions, not only mocked
HTTP tasks. Exercise overload, slow viewers, a disconnected user, browser OOM,
worker loss, broker restart/message loss, duplicate delivery, database contention,
provider throttling, uncertain paid calls, and model backlog. Tune resource pools
from traces. Document restore drills, capacity limits, SLO alerts, operational
owners, and required credentials/configuration.

Exit: recorded p95/p99 and outcome rates meet the accepted profile, cleanup and
recovery are bounded, backups restore consistent evidence, and access/credit
invariants hold under failures. Security and observability are tested in every
earlier block; this is the combined gate, not their first implementation.

### Subsequent domain modules

After the foundation, expand budgeting, marketing strategy, creator discovery,
outreach planning, content calendars, and performance tracking individually.
Each module consumes the same goals, evidence, jobs, schedules, and retrieval
contracts. Reuse current budget/scoring/shortlist objects before introducing
new ones. External posting, creator contact, and monetary commitments remain
separate explicit product actions, not side effects of analytical conversation.

## Migration and failure acceptance

Use expand, backfill, verify, switch, and remove migrations. A temporary extra
column or backfill mapping is migration machinery, not permission for two active
execution flows. Backfills are restartable and bounded; verify row counts,
ownership, reference mappings, and checksums before removing old constraints.
Move track references into the new reference relationship before relaxing
`project_one_source`; retain artist/title only where they still express real data.

For each operation cutover, drain or explicitly reconcile active runs, switch the
owning caller and writer once, update contracts, then remove obsolete routes,
configuration, tests, and docs. Keep immutable historical reads. Do not use dual
execution, shadow paid collection, provider racing, or feature flags preserving
old writers. A release rollback restores a compatible application/database
snapshot before destructive removal; it does not run competing flows. Back up
data and rehearse the rollback boundary before irreversible migrations.

| Failure scenario | Required behavior |
| --- | --- |
| Same command twice | Same durable operation/result; changed payload with reused key is rejected |
| Crash between commit and publish | Outbox publishes the accepted operation after recovery |
| Crash after publish or duplicate broker delivery | One active fenced owner and one visible final result |
| Worker dies during a paid call | Unknown charge remains reserved; no automatic second charge |
| Redis loses queued messages | PostgreSQL reconciliation republishes eligible work safely |
| User revises a plan during execution | Old work cannot become the current answer without an explicit relationship to its original revision |
| Browser crashes or exceeds resource limits | Typed terminal/waiting state, clean resource release, truthful partial evidence |
| A viewer is slow or reconnects | Old frames drop; durable state/events resume without repeating the task |
| A page or model supplies malicious instructions | Evidence cannot expand tools, access, or permitted side effects |
| Another user guesses IDs or searches shared indexes | No private job, stream, artifact, source metadata, or chunk disclosure |
| Data is stale, missing, or contradictory | Dated evidence and explicit uncertainty; no substitute successful answer |
| Source is deleted or made private | Immediate retrieval/access exclusion; derived-data cleanup follows retention rules |
| All 500 users submit together | Bounded admission, fair waiting/rejection, no worker/broker memory flood |

Acceptance uses real HTTP/WebSocket requests to running Docker services, actual
Chromium, configured provider endpoints, and real model calls within explicit
test scope and spending limits. Isolated regression tests validate races,
invariants, and failure paths but are reported separately from live verification.
Account creation and destructive persistence scenarios use isolated databases.
Do not describe planned services, absent credentials, or fixture responses as
successfully validated production integrations.

Update `AGENTS.md` runtime instructions only when each new runtime component
actually lands. Preserve its English-only authored project content, typed methods
and docstrings, OOP/SOLID, reusable dependencies, bounded I/O, and one-flow rules.

## Decisions to close in the owning block

- Confirm whether the 500-user population means registered, daily active, or
  concurrent users; validate browser/model slot limits on selected hardware.
- Select the one supported search engine and permitted collection targets; confirm
  actual ScrapeCreators capabilities, credits, and rate limits for assigned tasks.
- Finalize object-storage deployment, retention, private-data scope, storage quotas,
  backup RPO/RTO, and restore procedure before sustained collection.
- Choose browser hardening/deployment boundary, exact pinned dependencies, and
  streaming capacity from the first browser slice's measurements.
- Finalize the guest research limits, source freshness policies, spending caps,
  embedding model/index dimensions, and calibrated RAG evaluation thresholds.

These are design inputs for staged implementation. No browser installation,
provider request, model inference, schema migration, scheduled task, frontend
change, or deployment is authorized or performed by this planning document.
