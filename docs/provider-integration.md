# Provider, scoring and research integration

ScrapeCreators supplies TikTok creator, video and audience data. The modules below
normalize vendor responses, account for credits, score creators and videos, and
prepare idea research for the shared `CopyGenerator`. Discovery and research
operations that compose them are not part of the published API yet.

| Module | Responsibility |
| --- | --- |
| `integrations/scrapecreators/requests.py` | Endpoints, credit costs, validated request parameters, cache keys, TikTok URLs |
| `integrations/scrapecreators/client.py` | Bounded HTTP transport, API key rotation, charge-aware errors |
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

The client sends one GET with an 18 s timeout and a 4 MiB response limit, never
follows redirects, and never retries a request except by rotating keys.

- 4xx/5xx responses cost 0 credits and fail with outcome `ERROR`. Status mapping:
  401/403 `PROVIDER_NOT_CONFIGURED`, 402 `QUOTA_EXCEEDED`, 429 `RATE_LIMITED`,
  400 `SCHEMA_CHANGED`, 404 and 5xx `UPSTREAM_UNAVAILABLE`.
- A connection failure before the request was sent costs 0 (`ERROR`).
- A timeout or disconnect after sending, a non-JSON body, or `success=false`
  without `credits_charged` has outcome `UNKNOWN`: the reserve stays until it is
  reconciled manually.

Keys are configured as an ordered list. A key answering 401/402/403, or reporting
`credits_remaining=0`, is retired and the same request moves to the next key.
Ambiguous failures, 429 and 5xx never rotate. When every key is retired the call
fails with `QUOTA_EXCEEDED` if any key ran out of credits, else
`PROVIDER_NOT_CONFIGURED`. Only a 12-character key fingerprint (`key_id`) is
stored or logged.

`QuotaCalculator` works per key. B0 is the first successful balance before any
paid row of that key, else the confirmed initial credits; later balances only lower
the floor. Spendable credits are
`max(0, min(spendLimit - committed, Σ keyFloor - demoReserve))`; with no known B0
nothing may be spent. Persisting per-key quota requires an `ApiCall.key_id` column.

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
docker compose exec -T web python manage.py test backend.core.tests.test_scrapecreators backend.core.tests.test_scoring backend.core.tests.test_research --noinput
```

Tests use synthetic fixtures and in-memory HTTP responses. They never contact the
provider or spend credits.
