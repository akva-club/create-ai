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
| Solo plans, research, draft recovery, locking, edits, metrics and recipient identity | `test_campaign`, `test_content_plan`, `npm --prefix frontend run check:summary` |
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

Behind HTTPS with `DJANGO_COOKIE_SECURE=1`, the client inside the container cannot
send the secure cookies over plain HTTP. Check the public origin from another host
instead; writes send the browser `Origin` header that HTTPS CSRF checks require:

```bash
uv run python -m scripts.check_live --base-url https://api.example.com
```

## 4. Provider preflight

```bash
docker compose exec -T web python manage.py provider_balance
```

This prints each key fingerprint with its remaining credits, and the amount available
to spend under `CREDIT_SPEND_LIMIT` and `CREDIT_RESERVE`. Stop if any call is
unresolved, or if the available amount is below the smoke bound.

## 5. Paid smoke

The smoke calls every API operation over real HTTP: it checks that anonymous requests
are denied, then walks two new projects through the product flow and signs out.

| Step | Operation | Credits |
| --- | --- | --- |
| 1 | REST and GraphQL `health` | 0 |
| 2 | Anonymous access: every private GraphQL operation returns `AUTH_REQUIRED`; upload, audio and export return 401; unconfigured provider logins return `AUTH_NOT_CONFIGURED` | 0 |
| 3 | Session check | 0 |
| 4 | Guest proposal for a public track URL | model call |
| 5 | Audio upload of a generated WAV file | 0 |
| 6 | Audio download, byte-identical to the upload | 0 |
| 7 | `createProject` from the upload | 0 |
| 8 | `createProject` from a public track URL | 0 |
| 9 | `saveBrief` | 0 |
| 10 | `searchCreators` | up to 12 |
| 11 | `setShortlist` with the two best matches | 0 |
| 12 | `setCreatorRate` and the budget | 0 |
| 13 | `verifyAudience` of the first creator | 26 unless saved |
| 14 | `refreshCreatorMetrics` of the first creator | up to 2 |
| 15 | `generateCampaign` with the saved search selected | model call |
| 16 | `saveOutreachDraft` | 0 |
| 17 | `ideaResearchPlan` | 0 |
| 18 | `runIdeaResearch` | 1 per query, model call |
| 19 | `regroupIdeaResearch` | 0, model call |
| 20 | `project` read-back of every record | 0 |
| 21 | JSON and Markdown export | 0 |
| 22 | `projects` lists both projects | 0 |
| 23 | `projectHistory` of every recorded collection | 0 |
| 24 | Logout, after which `projects` returns `AUTH_REQUIRED` | 0 |

OAuth sign-in through a configured provider needs a browser and is not covered.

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
  --intake-url https://open.spotify.com/track/<id> \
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
- a record is missing from the project read-back, the history or the export;
- an anonymous request or a request after logout is not denied.

The intake URL must be a track: a TikTok lookup would spend credits outside the
bound, so the script rejects it. Logout ends the session, so each run needs a fresh
cookie file. The smoke projects and the upload stay in the account as evidence of the
run.

Live confirmation: with fresh queries, all 24 steps passed against the local server
with `qwen3:4b`. The run charged 42 of at most 42 credits. Eighteen anonymous
operations were denied, and both unconfigured logins were refused. Intake read the
Spotify source, and the uploaded audio came back byte-identical. The search was
`LIVE` with five matches, and the audience estimate was bought. The refresh was
`MIXED`, research produced two ideas, and regroup charged nothing. After logout,
`projects` was denied. Reconciliation showed `committed` up by 42, the paying key
down by 42, and no unresolved calls.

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

- Another account's project is indistinguishable from a missing one.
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
