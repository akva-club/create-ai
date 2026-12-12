# Provider, scoring and research integration

ScrapeCreators supplies TikTok creator, video and audience data. The modules below
normalize vendor responses, account for credits, cache snapshots per project, score
creators and videos, and prepare idea research for the shared `CopyGenerator`.
Discovery and research operations that compose them are not part of the published
API yet; `application.provider_gateway()` is their entry point.

| Module | Responsibility |
| --- | --- |
| `integrations/scrapecreators/requests.py` | Endpoints, credit costs, validated request parameters, cache keys, TikTok URLs |
| `integrations/scrapecreators/client.py` | Key pool, bounded single-key HTTP transport, charge-aware errors |
| `integrations/scrapecreators/ledger.py` | `ApiCall` reservations under a global lock, paying-key choice |
| `integrations/scrapecreators/gateway.py` | Cached fetches, key rotation, snapshots and creator registration |
| `integrations/scrapecreators/parsing.py` | Creator, video, audience and balance normalization |
| `integrations/scrapecreators/provenance.py` | Stored provenance and read-time `isCached`/`isStale` flags |
| `integrations/scrapecreators/quota.py` | Spendable credits from ledger rows, per key |
| `common/text.py` | Text normalization and whole-word keyword matching |
| `common/copy.py` | English-copy, claim and placeholder rules shared with campaigns |
| `videos/metrics.py` | Exact counters, time windows, engagement rate and medians |
| `creators/scoring.py` | `content-v1` creator fit score |
| `research/scoring.py` | `idea-v1` video and idea scores |
| `research/planning.py` | Research request validation and query suggestions |
| `research/sampling.py` | Page merging, the aliased sample and model context |
| `research/validation.py` | Evidence, claim, copied-hook and foreign-name checks of ideas |
| `research/report.py` | Run status and the `ResearchData` document |

## Vendor endpoints

Source: docs.scrapecreators.com (read 2026-12-12). Not yet confirmed against live
responses; fixtures in `backend/core/tests/fixtures/scrapecreators/` are synthetic.

| Endpoint | Params | Credits | Envelope | Mapped fields |
| --- | --- | --- | --- | --- |
| `GET /v1/tiktok/search/users` | `query` | 1 | `users[].user_info` or `user_list[]` | `uid`, `unique_id`, `nickname`, `follower_count` |
| `GET /v1/tiktok/profile` | `handle` | 1 | `user`, `stats` | `user.id`, `uniqueId`, `nickname`, `signature`, `stats.followerCount` |
| `GET /v3/tiktok/profile/videos` | `handle`, `sort_by=latest`, `include_pinned=false` | 1 | `aweme_list` | `aweme_id`, `author.uid`, `create_time`, `desc`, `statistics.*` |
| `GET /v1/tiktok/search/keyword` | `query`, `date_posted`, `sort_by` | 1 | `search_item_list[].aweme_info` | as profile videos |
| `GET /v1/tiktok/user/audience` | `handle` | 26 | `audienceLocations[]` | `countryCode`, `percentage` |
| `GET /v1/account/credit-balance` | none | 0 | `creditCount` | `creditCount` |

Search results carry no bio; it comes from the profile. Counters stay exact decimal
strings, and 0 is distinct from unknown. Audience data is a partial provider estimate
without a measurement window. An unknown envelope raises `SCHEMA_CHANGED`.

## Calls and credits

The client sends one GET with one key, an 18 s timeout and a 4 MiB response limit,
and never follows redirects or retries.

- 4xx/5xx responses cost 0 credits and fail with outcome `ERROR`. Status mapping:
  401/403 `PROVIDER_NOT_CONFIGURED`, 402 `QUOTA_EXCEEDED`, 429 `RATE_LIMITED`,
  400 `SCHEMA_CHANGED`, 404 and 5xx `UPSTREAM_UNAVAILABLE`.
- A connection failure before the request was sent costs 0 (`ERROR`).
- A timeout or disconnect after sending, a non-JSON body, or `success=false`
  without `credits_charged` has outcome `UNKNOWN`: the reserve stays until it is
  reconciled manually.

Keys are configured as an ordered list (`SCRAPECREATORS_API_KEYS`, comma-separated).
A key answering 401/402/403, or reporting `credits_remaining=0`, is retired and the
gateway reserves the same request again on the next key, so every attempt has its
own ledger row. Ambiguous failures, 429 and 5xx never rotate. When every key is
retired the call fails with `QUOTA_EXCEEDED` if any key ran out of credits, else
`PROVIDER_NOT_CONFIGURED`. Only a 12-character key fingerprint (`key_id`) is
stored or logged. Retirement lasts for the process lifetime.

`QuotaCalculator` works per key. B0 is the first successful balance before any
paid row of that key, else the confirmed initial credits; later balances only lower
the floor. Spendable credits are
`max(0, min(spendLimit - committed, Σ keyFloor - demoReserve))`; with no known B0
nothing may be spent.

### Ledger

Every provider call has one `ApiCall` row. `CreditLedger.reserve` takes
`pg_advisory_xact_lock(7340201)`, recomputes the quota and inserts a `RESERVED` row
on the first active key whose known remaining credits cover the cost. The call is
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
| `REFERENCES` | as `VIDEOS` under `references` |
| `RESEARCH` | as `VIDEOS` |
| `AUDIENCE` | normalized estimate with `missingFields` |

A paid response that cannot be parsed is still charged in the ledger and stores no
snapshot.

### Settings and balance check

| Variable | Default | Meaning |
| --- | --- | --- |
| `SCRAPECREATORS_API_KEYS` | empty | Ordered keys; none configured raises `PROVIDER_NOT_CONFIGURED` |
| `CREDIT_SPEND_LIMIT` | 80 | Credits this deployment may commit in total |
| `DEMO_CREDIT_RESERVE` | 20 | Credits kept back from spending |
| `PROVIDER_INITIAL_CREDITS` | empty | Confirmed starting credits per key until a balance check succeeds |

```bash
docker compose exec -T web python manage.py provider_balance                # free balance call per key
docker compose exec -T web python manage.py provider_balance --ledger-only  # no provider call
```

The command prints remaining credits per `key_id` and the spendable amount. Run it
before the first paid call: without a known balance nothing may be spent.

## Scores

- `content-v1 = round(100 * (0.7 * keywordCoverage + 0.3 * min(medianEr / 0.10, 1)), 1)`.
  Keywords match the bio and every received caption. ER uses up to 10 newest videos
  of the last 30 days; with fewer than 3 valid videos `medianEr` is null and the
  match warns `INSUFFICIENT_SAMPLE`.
- `idea-v1 = round(100 * (0.50 * keywordCoverage + 0.25 * freshness + 0.25 * relativeLogViews), 1)`;
  an idea scores the mean of its reference videos.

All rounding is exact half-up.

## Research

Requests take 1-3 unique queries over 7 or 30 days (one credit each). Pages are
merged across queries, restricted to the exact window, scored, and the best 30
videos get aliases V01-V30. The model sees the first 18 descriptions with URLs,
emails, handles and phone numbers redacted, and returns `ResearchCopy`. Ideas citing
unseen aliases, non-English text, claims, placeholders, copied captions or names
not confirmed by the brief are dropped; if none remain the run fails with
`LLM_UNAVAILABLE`. No substitute ideas are produced.

## Open questions

- The vendor recommends a client timeout of at least 30 s; 18 s may record a slow,
  charged request as `UNKNOWN`.
- Whether `https://www.tiktok.com/@/video/<id>` resolves when the author is unknown.

```bash
docker compose exec -T web python manage.py test backend.core.tests.test_scrapecreators backend.core.tests.test_provider_gateway backend.core.tests.test_scoring backend.core.tests.test_research --noinput
```

Tests use synthetic fixtures and in-memory HTTP responses. They never contact the
provider or spend credits.
