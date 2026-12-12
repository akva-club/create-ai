# Image deployment

Two GitHub Actions entrypoints deploy matching pushes to `main`:

| Workflow | Triggered by | Deployed services |
| --- | --- | --- |
| `deploy-frontend.yml` | Frontend code, TypeScript contracts, frontend container configuration | Frontend Nginx container |
| `deploy-backend.yml` | Backend code, contracts, Python dependencies, backend container configuration | ASGI web, dispatcher, egress, Chromium worker |

Both also support **Run workflow** on `main`. Shared deployment-script changes
trigger both. Documentation-only changes do not trigger deployment. The shared
`deploy-image.yml` implements the build and delivery steps for both entrypoints.
It is callable only by another workflow, not an additional deployment entrypoint.

There are no test, lint, provider, or inference jobs in these workflows. The
frontend compilation is its normal production build. Backend deployment applies
database migrations. Compose readiness checks ensure containers started; they
are not application acceptance tests.

## GitHub configuration

Required repository secrets:

- `SERVER_HOST`: server hostname or IP address, without a username or URL scheme.
- `SERVER_USER`: SSH login user with Docker access.
- `SERVER_SSH_KEY`: the complete unencrypted private deployment key, including
  its PEM/OpenSSH header and footer.

Images are published to GHCR using the job's built-in `GITHUB_TOKEN` with
`packages: write`. No registry password secret is needed. The server uses a
temporary Docker registry configuration, removed after delivery. SSH keys remain
in the runner's temporary directory and are removed in the final workflow step.

Optional repository variables:

| Variable | Default and purpose |
| --- | --- |
| `SERVER_PORT` | `22`; SSH port |
| `SERVER_FRONTEND_PORT` | `18080`; loopback port of the frontend container |
| `SERVER_DEPLOY_PATH` | Existing backend Compose working directory when detected, otherwise `$HOME/akva-club` |
| `SERVER_KNOWN_HOSTS` | Public OpenSSH known-hosts entries; when unset, the runner obtains them with `ssh-keyscan` at first contact |

Frontend delivery also requires `SERVER_INGRESS_CONTAINER`: the existing HTTPS
Nginx container connected to `akva-club_default`. Its `/etc/nginx/conf.d` directory
must be a host bind mount writable by the SSH user. Existing Let's Encrypt live
and archive directories for `tiktok.akva.club` stay mounted at their original
paths; certificate keys never enter the repository or deployment bundle.

Set `SERVER_KNOWN_HOSTS` from independently verified host keys to pin the server
identity. SSH always uses `StrictHostKeyChecking=yes`; verification is never disabled.
An explicitly configured deployment directory must match the existing database
container's Compose working directory. Deployment must not switch an existing
database to a different bind-mount location.

## Server configuration

The server needs Bash, OpenSSH/SFTP, Docker Engine, Docker Compose v2 with `--wait`
support, and `flock`. The SSH user must be able to run Docker without an interactive
sudo prompt and write into the deployment directory. Images are built for the
architecture reported by the server: x86-64 or ARM64. ARM64 builds use emulation
on the standard GitHub runner.

No application checkout, Node installation, Python installation, or image build is
needed on the server. Delivery uploads only Compose configuration, the Chromium
seccomp profile, the environment template, and the deployment script.

The first backend delivery creates `.env` only if it is absent, using random
PostgreSQL and Django secrets. Application containers remain non-root even when
the SSH login user is root. Existing `.env`, uploads, browser captures, database
files, and broker volumes are preserved. An existing database without its `.env`
is an error requiring restoration of that configuration, not password regeneration.

The versioned `infrastructure/deploy/production.env` owns the production public
authentication origins, shared cookie domain, and secure proxy settings. Delivery
copies it to `/opt/akva-club/production.env` and loads it after the private `.env`.
Those five values in `.env` therefore apply to local execution only. Production
uses the explicitly versioned values below; changes belong in that file.

Production public configuration:

```dotenv
AUTH_BACKEND_ORIGIN=https://api-go.akva.club
AUTH_FRONTEND_ORIGIN=https://tiktok.akva.club
AUTH_COOKIE_DOMAIN=akva.club
DJANGO_COOKIE_SECURE=1
DJANGO_TRUST_PROXY=1
```

Use a cookie domain owned by the operator whose subdomains are all trusted.
Session cookies stay HttpOnly and SameSite=Lax. CSRF uses the explicit configured
origins; unrelated origins are not added to the allowlist. Register OAuth callback
URLs on `AUTH_BACKEND_ORIGIN` and route both domains through the trusted HTTPS ingress.

Configure the private `/opt/akva-club/.env` with database/Django secrets,
Google credentials according to [social authentication](social-auth-setup.md),
`OLLAMA_BASE_URL` and `OLLAMA_MODEL`, and any ScrapeCreators keys and spending
limits. Delivery does not install or download a model.

Provider credentials and OAuth registration are still required for public sign-in;
public domain configuration does not establish a working remote Qwen service.

The frontend has a deployment-managed `frontend.env` generated from
`SERVER_FRONTEND_PORT` on each frontend delivery:

```dotenv
FRONTEND_PORT=18080
```

Choose a dedicated loopback port that is not used by another service. The existing
HTTPS ingress routes `tiktok.akva.club` to `frontend:8080` over the shared Docker
network. Frontend Nginx serves the compiled SPA and forwards `/api/`, including
WebSockets, to the backend. Both proxies preserve browser Origin and request URI;
the TLS ingress overwrites the forwarded scheme. The host preview port remains on
loopback. Public DNS, certificates, and OAuth registration are operator configuration.

Frontend delivery installs the versioned `frontend-ingress.conf` into the ingress
bind mount as `tiktok.akva.club.conf`. It validates the candidate using the existing
ingress image and certificate mounts before atomically replacing that file, checks
the active configuration, then reloads Nginx. HTTP-to-HTTPS redirects and ACME
challenges remain supported. Other vhosts, including `api-go.akva.club.conf`, are
preserved. Invalid configuration fails deployment without replacing the active file.

## Build and delivery behavior

Frontend and backend use separate concurrency groups. An active deployment is not
cancelled midway through a container replacement. Each workflow publishes images
tagged with the commit SHA, then delivers their immutable registry digests. Buildx
caches frontend, backend, and Chromium layers independently. The first Chromium
build downloads the browser; subsequent code-only builds reuse that layer.

The server pulls images before acquiring the short deployment lock. Frontend
delivery recreates only its own container. Backend delivery starts required
PostgreSQL/Redis services, stops web/dispatcher/browser writers, runs migrations
from the new backend image, and replaces backend containers. This direct deployment
has a short backend interruption; it is not a zero-downtime rollout.

Independent Compose projects share `akva-club_default` for API traffic. Frontend
startup does not require the backend container to be present; unavailable API
requests remain explicit upstream errors. Frontend delivery neither changes backend
image selection nor runs its migrations. Backend delivery does not replace frontend.

The last successful image selections are stored separately:

- `frontend.images.env`: `FRONTEND_IMAGE`.
- `backend.images.env`: `BACKEND_IMAGE` and `BROWSER_IMAGE`.

Pending selections retain the `.pending` suffix until the selected component is
ready. Failed delivery is reported as failed; it does not silently launch an old
image. No deployment command deletes volumes, prunes images, or resets persistent
data. Database rollback requires a compatible schema and explicit operator action.

If an operator replaces `.env` with credentials that differ from the initialized
database, normal delivery fails. To restore the previous credentials explicitly,
run **Deploy backend** manually with `restore_database_configuration` enabled.
This operation reads the last web container's private environment on the server,
restores only database fields in `.env`, and preserves a private
`.env.before-database-restore` backup. It never prints credentials, changes the
database password, or deletes database records. It requires the previous web
container and rejects ambiguous configuration or an existing backup. Push-triggered
deployments never invoke this maintenance operation.

For maintenance, include the image-selection files explicitly:

```bash
docker compose --env-file .env --env-file production.env --env-file backend.images.env -f compose.yaml ps
docker compose --env-file frontend.env --env-file frontend.images.env -f compose.frontend.yaml ps
```

Technical references: [GHCR publishing](https://docs.github.com/en/actions/tutorials/publish-packages/publish-docker-images),
[Buildx cache](https://docs.docker.com/build/cache/backends/gha/), and
[dynamic Nginx upstreams](https://nginx.org/en/docs/http/ngx_http_upstream_module.html#resolve).
