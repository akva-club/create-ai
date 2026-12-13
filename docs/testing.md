# Testing and verification

Follow [local setup](setup.md) first. Rebuild the relevant images after code
changes. Use a disposable checkout with its own PostgreSQL directory and
private environment for tests that create or modify records.

## HACKSTAGE verification

On 13 December 2026 we checked the working tree in a separate Compose
project with a new PostgreSQL cluster. The live checks used a local web
container and a locally built Nginx image on the isolated backend network.

| Check | Observed result |
| --- | --- |
| Django configuration and migration drift | No issues or pending model changes |
| Nginx `/healthz` and proxied `/api/health/` | `ok` and a connected database |
| Guest preview in Chromium | **skip the brief** opened all five cards without a login |
| Public HTTP check | Passed session, CSRF, GraphQL, access control and guest input validation |
| Health, copy rules, track brief and video tests | All 73 passed, including a real FFmpeg render |
| Full backend suite, including the four modules above | All 460 passed |
| Frontend | Production build and all 11 `check:*` scripts passed |

These results include local changes to the application and tests that are
outside this documentation commit. The [revision used for the prompt history](https://github.com/akva-club/create-ai/commit/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7)
passed all 12 frontend checks and had two failing backend assertions.
The local rerun above includes updated checks for a null download URL on
failed renders and Claude's additional 12,000-token thinking allowance for
marketing requests.

Model and provider tests use controlled responses. This run did not
exercise Google authorization, paid TikTok searches, real model inference,
live Chromium research or GPU generation.

## Reproduce the checks

These commands run against the local API. The public HTTP check uses an
anonymous client by default and makes no inference or provider requests.

```sh
docker compose exec -T web python manage.py check
docker compose exec -T web python manage.py makemigrations --check --dry-run
docker compose exec -T web python -m scripts.check_live
```

The [AI development examples](prompt-history/README.md) refer to these four
test modules. Django creates and destroys a separate test database.

```sh
docker compose exec -T web python manage.py test \
  backend.core.tests.test_health backend.core.tests.test_copy \
  backend.core.tests.test_track_brief backend.core.tests.test_videos --noinput
```

For the complete backend suite and static checks, run

```sh
docker compose exec -T web python manage.py test backend.core.tests --noinput
uv run ruff check .
uv run ruff format --check .
uv run python scripts/check_quality.py
uv lock --check
```

For the frontend, use Node 24 or later. The build includes TypeScript checks.
See [package scripts](../frontend/package.json) for the other focused checks.

```sh
npm --prefix frontend ci
npm --prefix frontend run build
npm --prefix frontend run check:intake
npm --prefix frontend run check:budget
npm --prefix frontend run check:generation
```

## Checks with external dependencies

| Check | Scope and side effects |
| --- | --- |
| [Authenticated HTTP](../scripts/check_live.py) | With `CHECK_COOKIE_FILE` pointing to a private Netscape cookie file, the script reads projects and **logs out** the supplied account session. Use a dedicated test session. |
| [Browser acceptance](../scripts/check_browser.py) | With PostgreSQL, both Redis services and egress running, use `docker compose run --rm --no-deps -T browser python -m scripts.check_browser`. It creates a temporary database and artifacts, opens public pages, checks streaming and exercises worker recovery. |
| [Credit preflight](creators.md#check-available-credits) | Ledger-only mode stays local. Refreshing balances contacts ScrapeCreators and records balance observations. |
| [Paid smoke test](../scripts/smoke_live.py) | Writes projects and uploads, calls a model, spends up to 40 provider credits plus one per research query, and logs out on completion. Review `python -m scripts.smoke_live --help` in the web container. Use an isolated account and explicit approval for both spend and inference. |
