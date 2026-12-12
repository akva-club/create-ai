# Testing flow

Testing runs in six levels. Each level is cheaper and safer than the next. Levels 1
to 4 spend nothing and can run at any time. Level 5 spends provider credits and runs
model inference, and needs an explicit decision before every run. Level 6 closes
each paid run.

| Level | What it proves | Cost | Writes |
| --- | --- | --- | --- |
| 1. Static checks | Lint, format, language, signatures, migrations, lock | none | none |
| 2. Regression suite | Domain rules against fixtures and an isolated test database | none | test database only |
| 3. Live HTTP checks | The running server: database, session, CSRF, GraphQL, access control | none | none |
| 4. Provider preflight | Keys, balances and spendable credits | none (balance calls are free) | ledger balance rows |
| 5. Paid smoke | Every backend operation over real HTTP with real services | up to 42 credits, model calls | one project and its records |
| 6. Reconciliation | Charges match the smoke and no call is unresolved | none | none |

## 1. Static checks

```bash
uv run ruff check .
uv run ruff format --check .
uv run python scripts/check_quality.py
uv lock --check
docker compose exec -T web python manage.py check
docker compose exec -T web python manage.py makemigrations --check --dry-run
```

## 2. Regression suite

```bash
docker compose exec -T web python manage.py test backend.core.tests --noinput
```

The suite never contacts the provider or a model. Provider responses come from
synthetic fixtures in `backend/core/tests/fixtures/scrapecreators/` and stub vendors.
Model output comes from scripted generators.

| Risk | Tests |
| --- | --- |
| Envelopes, `success: false`, schema drift, HTTP 401/402/403/429, timeouts | `test_scrapecreators`, `test_provider_gateway` |
| Zero versus unknown counters, unknown dates, exact large IDs | `test_scrapecreators`, `test_scoring` |
| Credit ledger: reserves, UNKNOWN outcomes, key rotation, parallel reserves | `test_provider_gateway`, `test_scrapecreators` |
| Cache, refresh, partial results, private accounts, deadlines | `test_provider_gateway`, `test_discovery`, `test_research_service` |
| Engagement rate, `content-v1` and `idea-v1` scores | `test_scoring`, `test_research` |
| Copy rules, copied captions, borrowed names, invalid model output | `test_copy`, `test_campaign`, `test_research`, `test_ollama` |
| Research: window, deduplication, sample, regroup without HTTP | `test_research`, `test_research_service` |
| Ownership, sessions, CSRF, concurrent edits and operation locks | `test_sessions`, `test_shared`, `test_shortlist_history` |
| Public GraphQL contract | `test_contract` |

Concurrency tests run on real PostgreSQL connections in worker threads. For example,
two simultaneous reserves that only one credit covers must leave one `RESERVED` row
and one `QUOTA_EXCEEDED`.

## 3. Live HTTP checks

```bash
docker compose exec -T web python -m scripts.check_live
```

This checks the running application without creating records. With
`CHECK_COOKIE_FILE` set to a Netscape cookie file of a signed-in browser session, it
also checks project access and logout.

## 4. Provider preflight

```bash
docker compose exec -T web python manage.py provider_balance
```

This prints each key fingerprint with its remaining credits, and the amount available
to spend under `CREDIT_SPEND_LIMIT` and `CREDIT_RESERVE`. Stop if any call is
unresolved, or if the available amount is below the smoke bound.

## 5. Paid smoke

The smoke walks one new project through every backend operation in product order, over
real HTTP:

| Step | Operation | Credits |
| --- | --- | --- |
| 1 | Session check | 0 |
| 2 | `createProject` from a public track URL | 0 |
| 3 | `saveBrief` | 0 |
| 4 | `searchCreators` | up to 12 |
| 5 | `setShortlist` with the two best matches | 0 |
| 6 | `setCreatorRate` and the budget | 0 |
| 7 | `verifyAudience` of the first creator | 26 unless saved |
| 8 | `refreshCreatorMetrics` of the first creator | up to 2 |
| 9 | `generateCampaign` | model call |
| 10 | `saveOutreachDraft` | 0 |
| 11 | `ideaResearchPlan` | 0 |
| 12 | `runIdeaResearch` | 1 per query, model call |
| 13 | `regroupIdeaResearch` | 0, model call |
| 14 | `project` read-back of every record | 0 |
| 15 | JSON and Markdown export | 0 |

Prerequisites:

- Ollama is running with `OLLAMA_MODEL` installed.
- A Netscape cookie file of a signed-in session is available to the host.
- Fresh queries are used, so cached snapshots do not hide provider calls.

`CREDIT_SPEND_LIMIT` counts every credit charged since the ledger began. For a single
smoke run, raise it only for the web container, then restore it:

```bash
CREDIT_SPEND_LIMIT=200 docker compose up -d web
uv run python -m scripts.smoke_live \
  --cookie-file /path/to/cookies.txt \
  --source-url https://open.spotify.com/track/<id> \
  --search-query "indie pop acoustic cover" \
  --research-query "acoustic indie cover" --research-query "bedroom pop session" \
  --keyword indie --keyword acoustic --genre "indie pop" \
  --confirm-spend --confirm-inference
docker compose up -d web
```

Without both confirmation flags the script refuses to run and prints its credit
bound. It prints `PASS` or `FAIL` for each step, stops at the first failure, and
exits with status 1 unless every step passed. A step fails when:

- the operation returns an error;
- a status falls outside its contract (search not `LIVE`, `CACHED`, `MIXED` or
  `PARTIAL`, refresh not `MIXED`, regroup not `SAVED_DATA`);
- a model step is not `OLLAMA`;
- a step charges more than its bound, or regroup charges anything;
- a record is missing from the project read-back or the export.

The smoke project stays in the account as evidence of the run.

Live confirmation: with fresh queries, all 15 steps passed against the local server
with `qwen3:4b`. The run charged 42 of at most 42 credits in 17 successful provider
calls. The search was `LIVE` with five matches, the audience estimate was bought,
the refresh was `MIXED`, research produced two ideas, and regroup charged nothing.
Reconciliation showed `committed` up by 42, the paying key down by 42, and no
unresolved calls.

## 6. Reconciliation

```bash
docker compose exec -T web python manage.py provider_balance --ledger-only
docker compose exec -T web python manage.py provider_balance
```

The ledger-only report must show `unresolved calls 0`. Its `committed` total must grow
by the smoke's reported credits. The refreshed balance must fall by the same amount
on the paying keys. An unresolved call keeps its reserve until manual reconciliation
against the vendor's usage history.

## QA checklist

Alongside the smoke, QA confirms these behaviours through the API or the interface:

- Anonymous requests receive `AUTH_REQUIRED`. Another account's project is
  indistinguishable from a missing one.
- A second long operation on the same project, started while one runs, receives
  `OPERATION_IN_PROGRESS`.
- With available credits below a step's bound, the step receives `QUOTA_EXCEEDED` and
  makes no provider call.
- A repeated search or research with the same inputs within `CACHE_TTL_SECONDS` is
  `CACHED` and charges nothing.
- With Ollama stopped, campaign generation fails with `LLM_UNAVAILABLE`. Research keeps
  its paid sample, with generation mode `FAILED`, and can be regrouped once Ollama is
  back.
- Every generated text is English and contains no numbers, handles, prices, or
  audience claims.
