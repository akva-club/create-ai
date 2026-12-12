# Operations and recovery

## Diagnose services

```bash
docker compose ps
docker compose logs --tail 100 web postgres
curl --fail-with-body http://127.0.0.1:8000/api/health/
```

Health checks PostgreSQL with `SELECT 1`; it returns 503 when the database is
unavailable. The web service waits for a healthy database at startup. Within the
container, PostgreSQL is at `postgres:5432`, rather than the host's loopback address.
Changing a password in `.env` does not change the password of an existing cluster.

## Rebuild and migrate

```bash
./setup.sh
./start.sh
```

Setup rebuilds the web image and applies migrations without creating product data.
Startup requires an existing image and current migrations. Code changes require an
image rebuild; environment changes require container recreation.

```bash
docker compose exec -T web python manage.py showmigrations
docker compose exec -T web python manage.py migrate --check
```

## Generation failures

Ollama must be reachable at `OLLAMA_BASE_URL`, with `OLLAMA_MODEL` already installed.
A missing runtime or model returns `LLM_UNAVAILABLE`; neither requests nor startup
install models, retry generation, switch providers, or invent results.

An opening generation failure persists a `FAILED` campaign with no result and a public error.
A continuation failure leaves the last saved `DRAFT`. Use **Continue plan** to resume.
A failed rewrite or metric refresh preserves the existing post. Inspect credit
accounting before repeating a provider lookup.
Unexpected implementation errors propagate to the server error boundary and persist
an internal failure code. Inspect server logs for the original diagnostic cause.
Successful campaigns contain the exact saved evidence and input brief revision.

## Stop and preserve state

```bash
docker compose stop
./start.sh
```

Database and upload bind directories survive container replacement. Do not delete
`data/postgres/docker/` or `data/uploads/` to restart services. Inspect occupied ports
with `lsof -nP -iTCP:8000 -iTCP:55432 -sTCP:LISTEN`; management scripts do not terminate
unrelated processes.

Keep `.env` private and preserve `DJANGO_SECRET_KEY` across restarts. A missing key
is a configuration error. Setup fills missing secrets; it does not replace existing
values. Accounts are created only after verified Google authorization.
Password login and local signup are disabled. Existing account ownership is preserved,
and email matching never transfers ownership. Follow the [provider configuration
guide](social-auth-setup.md) for private credentials, callback URLs, and real verification.
Set `DJANGO_COOKIE_SECURE=1` when serving HTTPS. Enable `DJANGO_TRUST_PROXY=1` only
behind an ingress that overwrites forwarded scheme headers.

## Interrupted operations

The owning campaign service acquires one project operation lock. The transaction
that creates the lock ends before external I/O. Normal cleanup checks the lock token;
a process crash can leave a lock requiring reconciliation.

Before removing a crash lock, inspect its run, operation identifier, provider outcome,
and any associated `ApiCall` records. A `RUNNING` or `UNKNOWN` status is not evidence
that repeating an external operation is safe. Remove only a reconciled lock with
its matching token. There is no automatic replay of external operations.
