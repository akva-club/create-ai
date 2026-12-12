# Provider, scoring and research integration

ScrapeCreators supplies TikTok creator, video and audience data. The modules below
normalize vendor responses, account for credits, cache snapshots per project, score
creators and videos, and prepare idea research for the shared `CopyGenerator`.
Creator discovery is published through GraphQL; research operations are not yet.
`application.py` composes one key pool, ledger and caller per process and exposes
`provider_gateway()`, `credit_account()` and `creator_discovery()`.

| Module | Responsibility |
| --- | --- |
| `integrations/scrapecreators/requests.py` | Endpoints, credit costs, validated request parameters, cache keys, TikTok URLs |
| `integrations/scrapecreators/errors.py` | Provider error codes and `ProviderCallError` with its accounting facts |
| `integrations/scrapecreators/keys.py` | Ordered API keys, fingerprints and rotation state |
| `integrations/scrapecreators/client.py` | Bounded single-key HTTP transport |
| `integrations/scrapecreators/ledger.py` | `ApiCall` reservations under a global lock and their outcomes |
| `integrations/scrapecreators/calls.py` | One ledger row per attempt, key retirement and rotation |
| `integrations/scrapecreators/account.py` | Free balance checks and per-key balances |
| `integrations/scrapecreators/snapshots.py` | Cache lookup, snapshot persistence and creator registration |
| `integrations/scrapecreators/gateway.py` | Provider entrypoints for a project: cached snapshot or one accounted call |
| `integrations/scrapecreators/parsing.py` | Creator, video and audience normalization |
| `integrations/scrapecreators/provenance.py` | Stored provenance and read-time `isCached`/`isStale` flags |
| `integrations/scrapecreators/quota.py` | Spendable credits from ledger rows, per key |
| `creators/discovery.py` | `CreatorDiscovery`: search, audience verification, metric refresh |
| `creators/matches.py` | `CreatorMatch` assembly, search result, status and saved-result access |
| `creators/runs.py` | `SearchRunRecorder`: run start, final state and charged credits |
| `common/concurrency.py` | `ThreadedRunner`: bounded worker threads with per-thread DB connections |
| `common/text.py` | Text normalization, word tokens and whole-word keyword matching |
| `common/copy.py` | `CopyRules` claim and placeholder rules with their model instruction; `SourceCaptions` copied-hook check |
| `videos/metrics.py` | Exact counters, time windows, engagement rate and medians |
| `creators/scoring.py` | `content-v1` creator fit score |
| `research/scoring.py` | `idea-v1` video and idea scores |
| `research/planning.py` | Research request validation and query suggestions |
| `research/sampling.py` | Page merging, the aliased sample and model context |
| `research/validation.py` | Evidence, claim, copied-hook and foreign-name checks of ideas |
| `research/report.py` | Run status and the `ResearchData` document |
| `research/services.py` | `IdeaResearch`: plan, run and regroup |
| `research/ideas.py` | `IdeaWriter`: one model call and validation of its ideas |
| `research/rules.py` | Research copy rules and the model instruction |
| `research/runs.py` | `ResearchRunRecorder`: run start, final state and charged credits |
| `research/inspiration.py` | `pinned_inspiration`: a generated idea pinned to a video template |

## Vendor endpoints

Source: docs.scrapecreators.com (read 2026-12-12). Fixtures in
`backend/core/tests/fixtures/scrapecreators/` are synthetic.

| Endpoint | Params | Credits | Envelope | Mapped fields |
| --- | --- | --- | --- | --- |
| `GET /v1/tiktok/search/users` | `query` | 1 | `users[].user_info` or `user_list[]` | `uid`, `unique_id`, `nickname`, `follower_count`, `avatar_medium`/`avatar_thumb`/`avatar_larger.url_list[]` |
| `GET /v1/tiktok/profile` | `handle` | 1 | `user`, `stats` | `user.id`, `uniqueId`, `nickname`, `signature`, `avatarMedium`/`avatarThumb`/`avatarLarger`, `stats.followerCount` |
| `GET /v3/tiktok/profile/videos` | `handle`, `sort_by=latest`, `include_pinned=false` | 1 | `aweme_list`; private accounts: `account_private` only | `aweme_id`, `author.uid`, `create_time`, `desc`, `statistics.*` |
| `GET /v1/tiktok/search/keyword` | `query`, `date_posted`, `sort_by` | 1 | `search_item_list[].aweme_info` | as profile videos |
| `GET /v1/tiktok/get-trending-feed` | `region` (proxy country) | 1 | `aweme_list` | as profile videos |
| `GET /v1/tiktok/user/audience` | `handle` | 26 | `audienceLocations[]` | `countryCode`, `percentage` |
| `GET /v1/account/credit-balance` | none | 0 | `creditCount` | `creditCount` |

Search results carry no bio; it comes from the profile. Counters stay exact decimal
strings, and 0 is distinct from unknown. Audience data is a partial provider estimate
without a measurement window. An unknown envelope raises `SCHEMA_CHANGED`; a private
account's video page raises `ACCOUNT_PRIVATE` (still charged).

Live checks (2026-12-12) confirmed the users search, profile, video page, keyword
search, audience and balance envelopes. Latency was 2-8 s, with video pages up to 27 s.

## Calls and credits

The client sends one GET with one key, a 30 s socket timeout (per blocking read, as
the vendor recommends) and a 4 MiB response limit,
and never follows redirects or retries.

- 4xx/5xx responses cost 0 credits and fail with outcome `ERROR`. Status mapping:
  401/403 `PROVIDER_NOT_CONFIGURED`, 402 `QUOTA_EXCEEDED`, 429 `RATE_LIMITED`,
  400 `SCHEMA_CHANGED`, 404 and 5xx `UPSTREAM_UNAVAILABLE`.
- A connection failure before the request was sent costs 0 (`ERROR`).
- A timeout or disconnect after sending, a non-JSON body, or `success=false`
  without `credits_charged` has outcome `UNKNOWN`: the reserve stays until it is
  reconciled manually.

Keys are configured as an ordered list (`SCRAPECREATORS_API_KEYS`, comma-separated).
A key answering 401/402/403, or reporting `credits_remaining=0`, is retired by
`AccountedCaller`, which reserves the same request again on the next key, so every
attempt has its own ledger row. The balance endpoint reports remaining credits as
`creditCount` (`Endpoint.remaining_field`). Ambiguous failures, 429 and 5xx never
rotate. When every key is retired the call fails with `QUOTA_EXCEEDED` if any key ran out of credits, else
`PROVIDER_NOT_CONFIGURED`. Only a 12-character key fingerprint (`key_id`) is
stored or logged. Retirement lasts for the process lifetime.

`QuotaCalculator` works per key. B0 is the first successful balance before any
paid row of that key, else the confirmed initial credits; later balances only lower
the floor. Spendable credits are
`max(0, min(spendLimit - committed, Σ keyFloor - creditReserve))`; with no known B0
nothing may be spent. Only configured keys contribute remaining credits; charges
of keys removed from the configuration still count against the spend limit.

### Ledger

Every provider call has one `ApiCall` row. `CreditLedger.reserve` takes
`pg_advisory_xact_lock(7340201)`, recomputes the quota and inserts a `RESERVED` row
on the first active key whose known remaining credits cover the cost
(`QuotaStatus.payer`). The call is
sent after that transaction commits; a second short transaction sets `SUCCESS`,
`ERROR` or `UNKNOWN` with the charge, reported remaining credits, latency and
`error_code`. No transaction is held across the network call.

### Cache

`ProviderGateway` reuses the newest snapshot of the same project and cache key for
`CACHE_TTL_SECONDS` (default 300) unless `refresh` is set; a hit makes no call and no
ledger row. Audience estimates (26 credits) are bought only with `refresh`; without
it the latest one of any age is returned and flagged `isStale` after 24 hours. A
profile response creates or updates the `Creator` by provider ID. Snapshot data:

| Kind | Data |
| --- | --- |
| `SEARCH` | `{"creators": [...]}` |
| `PROFILE` | normalized creator with `providerId` and `missingFields` |
| `VIDEOS` | `{"videos": [...], "returnedCount", "duplicateCount", "invalidCount"}` |
| `REFERENCES` | as `VIDEOS` |
| `RESEARCH` | as `VIDEOS` |
| `TRENDING` | as `VIDEOS`, in feed order |
| `AUDIENCE` | normalized estimate with `missingFields` |

A paid response that cannot be parsed is still charged in the ledger and stores no
snapshot.

[Marketing](marketing.md#tiktok-trends) reuses the most-liked keyword cache for
topic searches. Trending feed pages have separate cache keys per proxy country.

### Settings and balance check

| Variable | Default | Meaning |
| --- | --- | --- |
| `SCRAPECREATORS_API_KEYS` | empty | Ordered keys; none configured raises `PROVIDER_NOT_CONFIGURED` |
| `CREDIT_SPEND_LIMIT` | 80 | Credits this deployment may commit in total |
| `CREDIT_RESERVE` | 20 | Credits kept back from spending |
| `PROVIDER_INITIAL_CREDITS` | empty | Confirmed starting credits per key until a balance check succeeds |

```bash
docker compose exec -T web python manage.py provider_balance                # free balance call per key
docker compose exec -T web python manage.py provider_balance --ledger-only  # no provider call
```

The command prints remaining credits per `key_id` and the spendable amount. Run it
before the first paid call: without a known balance nothing may be spent.

## Creator discovery

| Mutation | Credits | Result |
| --- | --- | --- |
| `searchCreators(projectId, query)` | up to 12 | new `SearchRun` |
| `verifyAudience(projectId, creatorId, refresh)` | 0 or 26 | `AudienceSnapshot` |
| `refreshCreatorMetrics(projectId, searchRunId, creatorId)` | up to 2 | new `SearchRun` |

Each mutation takes the project's operation lock and records its provider calls
under the run's operation ID; `creditsCharged` is their known charge.

**Search.** The query comes from the user (1-200 characters) and scoring uses the
latest brief's keywords. The upper bound of 12 credits must be spendable before
the run starts. One users search, then the first five creators are enriched in
parallel (a profile and one page of newest videos each, on up to five worker
threads with their own database connections), then one references page. Fresh
snapshots of the project are reused. After 75 s no new call starts; skipped steps
are recorded as `DEADLINE_EXCEEDED`. A failed profile drops the creator; a failed or
private (`ACCOUNT_PRIVATE`) video page keeps it with `VIDEO_PAGE_INCOMPLETE`; both
add a partial error. Live video pages answered in 3-27 s; a parallel search took 17 s.

| Status | Meaning |
| --- | --- |
| `LIVE` / `CACHED` / `MIXED` | all sources fetched / all reused / both |
| `PARTIAL` | at least one step produced no data |
| `EMPTY` | the provider found no creators |
| `FAILED` | the users search failed; the error is raised and saved |

**Audience.** Only creators from the project's saved results qualify. The latest
estimate is reused; one is bought when none is saved or `refresh` is true. A creator
with a saved estimate is marked `PROVIDER_ESTIMATE` in later searches.

**Refresh.** Copies a completed run with the same brief and query, refetches the
creator's profile and videos past the cache, re-scores that creator and saves the
copy as `MIXED`. Other matches, references and the search source are kept.

## Scores

- `content-v1 = round(100 * (0.7 * keywordCoverage + 0.3 * min(medianEr / 0.10, 1)), 1)`.
  Keywords match the bio and every received caption. ER uses up to 10 newest videos
  of the last 30 days; with fewer than 3 valid videos `medianEr` is null and the
  match warns `INSUFFICIENT_SAMPLE`.
- `idea-v1 = round(100 * (0.50 * keywordCoverage + 0.25 * freshness + 0.25 * relativeLogViews), 1)`;
  an idea scores the mean of its reference videos.

All rounding is exact half-up.

## Research

`ideaResearchPlan(projectId, queries, days)` estimates the credit cost without
provider or model configuration. An empty query list requests up to three
suggestions from the latest brief (keywords, keywords + genre, keywords + POV).
Selecting `availableToSpend` additionally requires the configured credit ledger.
The Video card requests only `queries` when opened.

`runIdeaResearch(projectId, queries, days)` takes 1-3 unique queries over 7 or 30
days (one credit each) and requires that many spendable credits. The pages are
fetched in parallel; none starts after 55 seconds. Pages are merged across queries,
restricted to the exact window, scored, and the best 30 videos get aliases V01-V30.
The model sees the rules, track, brief notes and video concept when present.
It receives the first 18 descriptions, each cut to 140
characters, with URLs, emails, handles and phone numbers redacted; with the rules
after the descriptions it echoed template text. It writes one `ResearchIdeaCopy` per
call, up to three calls of at most 60 seconds each, within the rest of the
200-second budget; each call sees the ideas already written and starts only with
at least 20 seconds left. A failed call keeps the earlier ideas. Ideas citing unseen aliases,
non-English text, claims, placeholders, copied captions or borrowed names are
dropped. No substitute ideas are produced. A borrowed name is a word the captions
capitalize as a hashtag or right after another word or comma, never write in
lowercase, and the brief, track and queries do not contain; an idea borrows it only
where it capitalizes the word the same way, so "they play" passes and "in Newcastle"
does not.

| Outcome | Status | Generation mode | Error |
| --- | --- | --- | --- |
| Ideas saved | `LIVE`, `CACHED`, `MIXED` or `PARTIAL` | `OLLAMA` | empty |
| No video in the window | `EMPTY` (or `PARTIAL`) | `NOT_RUN` | `INSUFFICIENT_DATA` |
| Model, validation or deadline failure | page status | `FAILED` | its code and message |
| Every page failed | `FAILED`, error raised | `NOT_RUN` | first page error |

A run's `data` is `null` while it is `RUNNING` and after it is `FAILED`: neither
saved a sample. Every other status carries the full `ResearchData`, so clients
show a run without data by its status and error, and offer regroup only when
`data.videos` is not empty.

A failed generation keeps the paid sample, so `regroupIdeaResearch(projectId,
researchRunId)` can ask the model again: it saves a `SAVED_DATA` run with the
parent's brief, window, sample and statistics, `scope: SAVED_DATA`,
`parentResearchRunId`, and new ideas. It charges nothing and makes no provider or
balance calls. The model rules include the `CopyRules` instruction, so the
prohibited terms it is told about are exactly those validation rejects.

`pinned_inspiration(project, researchRunId, ideaId)` reads one generated idea for a
video template; `payload()` matches the template `inspiration` object.

Live confirmation: two suggested queries over 7 days cost 2 credits and returned 60
records, 57 unique in the window; the sample kept 30 and the model saw 18. Over GraphQL
HTTP, a repeat run from cache cost nothing and `qwen3:4b` produced three valid ideas
in about 9 seconds; regrouping it saved a `SAVED_DATA` run with no credits.

## Open questions

- Whether `https://www.tiktok.com/@/video/<id>` resolves when the author is unknown.

```bash
docker compose exec -T web python manage.py test backend.core.tests.test_scrapecreators backend.core.tests.test_provider_gateway backend.core.tests.test_discovery backend.core.tests.test_scoring backend.core.tests.test_research backend.core.tests.test_research_service backend.core.tests.test_copy --noinput
```

Tests use synthetic fixtures and in-memory HTTP responses. They never contact the
provider or spend credits.
