# AKVA CLUB

A modular Django API for promotion projects, saved creator evidence, budgets,
outreach drafts, and campaign generation. The ASGI web service runs with Uvicorn in
its own Docker container alongside PostgreSQL 17 and isolated browser infrastructure.

The proposed [creator growth architecture and migration plan](docs/architecture-migration-plan.md)
describes the staged transition to evidence-based dialogue, Chromium sessions,
durable jobs, reusable source storage, scheduled collection, Redis, and RAG. It is
a staged plan. The first browser collection block is implemented; see
[Chromium collection and live guidance](docs/browser-collection.md) for its API,
limits, setup, and real acceptance checks. Remaining blocks are planned.

GitHub Actions deploys frontend and backend images independently on matching pushes
to `main`. Read [image deployment](docs/deployment.md) for server configuration,
the three SSH secrets, manual deployment, and image version handling.

## Run

Install Docker with Compose v2 and Python 3 for the local management script.
Application dependencies are installed inside the image from `uv.lock`.

```bash
./setup.sh
./start.sh
```

Setup creates private `.env` configuration, fills missing secrets, builds the image,
starts PostgreSQL, and applies migrations. Existing secrets and data are preserved.
Startup uses the existing image, checks migrations, and starts the services in the
background without downloading dependencies or models.

```bash
docker compose ps
docker compose logs -f web
docker compose stop
```

| Resource | Address |
| --- | --- |
| HTTP health | `GET http://127.0.0.1:8000/api/health/` |
| GraphQL | `POST http://127.0.0.1:8000/api/graphql/` |
| Session | `GET/DELETE http://127.0.0.1:8000/api/session/` |
| Task analysis | `POST http://127.0.0.1:8000/api/intake/` |
| Audio upload | `POST http://127.0.0.1:8000/api/uploads/` |
| Project export | `GET http://127.0.0.1:8000/api/projects/<UUID>/export?format=json` |
| PostgreSQL from host tools | `127.0.0.1:55432` |
| PostgreSQL from the web container | `postgres:5432` |

Database files remain in `data/postgres/docker/`; audio files remain in `data/uploads/`.
`LOCAL_UID` and `LOCAL_GID` match storage permissions to the host user. Compose supplies
the internal database address to the web container. `.env` contains a host database
address for development tools.

## Accounts

Google is the only authentication and registration method. A successful
first provider login creates a passwordless account; later logins reuse the provider
identity. Direct username/password login and local signup are disabled. Existing
user and project records are preserved; matching email addresses never link accounts.

Configure the private OAuth environment values using
[the setup guide](docs/social-auth-setup.md), then recreate web. Google can use local
HTTP. Missing provider configuration
returns an explicit error and is reported in `GET /api/session/`.

The frontend uses the server-owned Google OAuth flow, with no
password form or browser provider SDK. Provider forms use the canonical `authOrigin`
returned by the session API. The shared session contract exposes `user.id`, `email`,
`displayName`, and provider readiness. Read the [frontend authentication contract](docs/frontend-social-auth.md)
for callback, CSRF, account isolation, and logout behavior.

Local frontend and Qwen setup is documented in [local testing](docs/local-testing.md).

Submit a supported music, YouTube or TikTok link for a campaign proposal, estimated
budget and five cards. Metadata guides the choice of a song, blog, news, tutorial or other campaign. A guest receives a signed preview. A signed-in user receives a saved
project, brief and linked conversation. See [intake and parsing limits](docs/intake.md).

Read [release marketing](docs/marketing.md) for channel discovery, the saved strategy,
listening pages and performance reports.

See [campaign budget](docs/budget.md) for allocation, package comparisons,
simulations and expense tracking.

## Supported API

Queries: `health`, `projects`, `project`, `projectHistory`, and `ideaResearchPlan`.
Mutations: `createProject`, `saveBrief`, `setShortlist`, `setCreatorRate`,
`applyBudget`, `recommendBudget`,
`saveOutreachDraft`, `generateCampaign`, `continueCampaign`, `saveCampaignPost`,
`regenerateCampaignPost`, `refreshCampaignPost`, `suggestCreatorDirections`, `searchCreators`, `verifyAudience`,
`refreshCreatorMetrics`, `runIdeaResearch`, and `regroupIdeaResearch`.

Content plans use the current brief and optionally saved creator and video research.
Choose a goal, start date, production constraints and cadence over 7, 14 or 30 days.
Each scheduled post has an individual script. Collaborations are optional. See
[campaign integration](docs/campaign-integration.md) for editing and measurement.

Ollama campaign generation requires an available model configured through
`OLLAMA_BASE_URL` and `OLLAMA_MODEL`. For Ollama running on the host, use
`http://host.docker.internal:11434`. Model installation is an explicit operator action;
startup and health checks never download a model or run inference.
Set `LLM_PROVIDER=claude` with `ANTHROPIC_API_KEY` to generate with Claude instead;
`ANTHROPIC_MODEL` defaults to `claude-haiku-5-5`. `LLM_PROVIDER=ollama` switches back.

Campaign generation writes up to three posts per model request. The first failure
leaves a `FAILED` run. A failed continuation preserves the saved `DRAFT` for an
explicit retry. Every run retains its input brief and selected evidence.

Creator discovery, audience refresh, and research use the configured ScrapeCreators
integration with persisted credit accounting. Video generation is not implemented.
Existing searches, snapshots, research runs, templates, and renders remain readable
through project history and exports. Project/shortlist edits can use saved evidence.

All authored project content and application errors use English. Coding rules are
in [AGENTS.md](AGENTS.md).

## Structure

| Module under `backend/core/` | Responsibility |
| --- | --- |
| `intake` | Source inspection, campaign proposals, grounded chat and account history |
| `projects` | Project ownership, creation, history, and exports |
| `briefs` | Structured validation and sequential brief revisions |
| `creators` | Saved creator membership, shortlist, rates, and budget |
| `campaigns` | Saved context, copy validation, deterministic assembly, and generation |
| `outreach` | Recipient-specific invitations and draft revisions |
| `research`, `videos` | Persisted historical records and public serialization |
| `uploads` | Audio validation, bounded storage, and authorized file delivery |
| `sessions` | Google identities, session logout, and authorization |
| `integrations` | Typed Ollama transport and persisted API accounting records |
| `common` | Shared contracts, identifiers, validation, and operation locking |
| `api` | HTTP/GraphQL boundaries and public-field projection |
| `application.py` | Composition and reuse of configured service objects |

Each domain owns its models, contracts, serializers, and GraphQL operations.
`core/schema.py` composes the supported API; `core/models.py` registers domain models
without changing their tables or migration history.

SDL lives in [contracts/graphql/](contracts/graphql/); TypeScript declarations live
in [contracts/types/](contracts/types/) and are exported from [contracts/types.ts](contracts/types.ts).
Export the supported SDL with:

```bash
docker compose exec -T web python -m backend.core.api.contract
```

See [interfaces](contracts/interfaces.md), [campaign integration](docs/campaign-integration.md),
and the [runbook](docs/runbook.md) for operational details.

## Verify

Rebuild the image before checking changed application code inside a container:

```bash
./setup.sh
./start.sh
docker compose exec -T web python manage.py check
docker compose exec -T web python manage.py migrate --check
docker compose exec -T web python manage.py makemigrations --check --dry-run
docker compose exec -T web python manage.py test backend.core.tests --noinput
```

Acceptance checks use actual HTTP requests, the running Django server, and PostgreSQL.
The account HTTP suite starts a real server against an isolated test database and
checks persisted session fixtures, projects, ownership, CSRF, and logout. These
fixtures are not evidence of a real Google authorization.
Unit tests remain separate regression checks and are not evidence of live service availability.

Verify the running local Docker API directly:

```bash
docker compose exec -T web python -m scripts.check_live
```

Authenticated checks require a cookie file from a completed real OAuth login.
See [social authentication verification](docs/social-auth-setup.md#real-verification).
Public checks report missing provider configuration and do not claim a successful
provider login. Neither startup nor these checks create accounts or run inference.

The full flow, from static checks to the paid end-to-end smoke and credit
reconciliation, is in [testing](docs/testing.md).

For host lint tools, install locked dependencies with `uv sync --frozen`, then run:

```bash
uv run ruff check .
uv run ruff format --check .
uv run python scripts/check_quality.py
uv lock --check
```

The quality check enforces English source text, complete function signatures, and
function docstrings. Dependency notices are in [docs/notices.md](docs/notices.md).
