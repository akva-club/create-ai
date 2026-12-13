# Deploy and recover GO TO TRENDS

Two GitHub Actions workflows publish images to GHCR and deliver them by
digest. Both accept manual runs on `main`. Pushes to `main` trigger them
according to their path filters. Changes confined to `docs/` and the root
README do not trigger deployment.

| Workflow | What changes on the server |
| --- | --- |
| [Deploy backend](../.github/workflows/deploy-backend.yml) | Web, dispatcher, egress and Chromium images plus database migrations |
| [Deploy frontend](../.github/workflows/deploy-frontend.yml) | Nginx and the compiled React app |

The [shared workflow](../.github/workflows/deploy-image.yml) builds for the
server architecture. It runs the frontend build and container readiness
checks. Run [tests](testing.md) independently before deployment.

## Configure the server

The SSH account needs Bash, OpenSSH/SFTP, Docker with Compose v2 and
`--wait`, `flock`, and write access to the deployment directory.
Configure these GitHub repository settings.

| Setting | Purpose |
| --- | --- |
| Secrets `SERVER_HOST`, `SERVER_USER`, `SERVER_SSH_KEY` | Deployment host, SSH account and private key |
| `SERVER_KNOWN_HOSTS` | Pin independently verified public host keys. If unset, the runner collects keys on first contact. |
| `SERVER_PORT` and `SERVER_FRONTEND_PORT` | SSH port 22 and frontend loopback port 18080 by default |
| `SERVER_DEPLOY_PATH` | Use the existing backend Compose directory. The default on a new server is `$HOME/akva-club`. |

The [delivery script](../infrastructure/deploy/remote.sh) preserves the
existing database directory. On first backend deployment it creates a
private `.env` with generated database and Django secrets if there is no
existing cluster. Restore the original environment when recovering an
existing installation. Configure [Google, model, provider and worker settings](setup.md)
in that private file.

[Production settings](../infrastructure/deploy/production.env) load after
`.env`. They set the frontend origin to `https://tiktok.akva.club`, the backend
origin to `https://api-go.akva.club`, the cookie domain to `akva.club` and
enable secure cookies and trusted proxy handling. Keep the public HTTPS
gateway and certificates separately configured. The gateway must overwrite
the forwarded scheme and forward WebSocket upgrades. Register the Google
callback on the backend origin at `/api/session/google/callback/`.

## Verify a deployment

The backend deployment starts PostgreSQL and both Redis services, stops
writers, migrates and restarts the backend. Expect a short interruption.
The frontend uses the shared `akva-club_default` network. The GPU worker
runs separately.

From the deployment directory, inspect the active image selections.

```sh
docker compose --env-file .env --env-file production.env --env-file backend.images.env -f compose.yaml ps
docker compose --env-file frontend.env --env-file frontend.images.env -f compose.frontend.yaml ps
curl -fsS http://127.0.0.1:8000/api/health/
curl -fsS http://127.0.0.1:18080/healthz
curl -fsS http://127.0.0.1:18080/api/health/
```

Substitute the configured frontend port if different. The last two checks
separate Nginx readiness from connectivity to Django. A remaining `.pending`
image file marks an unfinished deployment. Check the workflow logs, running
images and migration status before choosing a compatible release.

## Diagnose a failure

Use `docker compose ps` and `docker compose logs --tail 100 web postgres`
locally. On the server, keep the same `--env-file` and `-f` options as in
the commands above when inspecting logs.

| Symptom | First checks |
| --- | --- |
| `/api/health/` returns 503 | Check PostgreSQL health, connection settings and the existing cluster credentials. |
| Frontend works but `/api/` returns 502 | Check the web service and the shared network. In local development check [which API the frontend targets](setup.md#connect-a-local-frontend-to-the-local-api). |
| Login unavailable | Inspect `providers.google` and `authOrigin` in `/api/session/`. Verify the callback URI, cookie domain and forwarded scheme. |
| `LLM_UNAVAILABLE` or `CONFIGURATION_ERROR` | Check the selected model, credentials, token limits and timeout. Resume a saved draft using its latest successful step. |
| Browser job stalls | Inspect `dispatcher`, `browser`, `egress` and both Redis services. Check write access to `data/browser/`. A stale browser lease can be recovered within the session deadline. |
| A video job stays queued | Check the [video worker](video.md#if-progress-stops) and its API destination. |
| `OPERATION_IN_PROGRESS` persists after a crash | Match the project lock to the active run and its operation ID. Inspect any provider charges before an operator clears a confirmed abandoned lock. |
| `UNKNOWN` or `RESERVED` provider outcome | Compare the local [ledger](creators.md#check-available-credits) with provider usage. Treat the reservation as committed until reconciled. |

For a mismatched database password, the manual backend workflow has a
`restore_database_configuration` input. It restores database fields from
the previous web container and saves a private `.env.before-database-restore`
backup. It requires the previous container and stops if that backup already
exists. It leaves the database password and records intact.

Use `docker compose stop` for local shutdown. Keep the private environment,
[bind directories and broker volume](architecture.md#runtime) across restarts.
