# Web gateway

This branch holds only the public HTTPS gateway of the server. It is kept apart from
the application code on `main`. One Nginx container terminates TLS for every public
domain and forwards each domain to its application container over the Docker
network `akva-club_default`:

| Domain | Upstream | Serves |
| --- | --- | --- |
| `tiktok.akva.club` | `frontend:8080` | The SPA; its container forwards `/api/` to the backend |
| `api-go.akva.club` | `web:8000` | The backend API, OAuth callbacks and WebSockets |

The application deployment (see `docs/deployment.md` on `main`) creates the network
and the `frontend` and `web` containers. Upstream names resolve on each request. If an
application container is being replaced, its domain answers 502 until it is back, and
the other domain keeps working.

## Layout

| Path | Purpose |
| --- | --- |
| `compose.yaml` | The `web-gateway` container: ports 80 and 443, read-only, pinned Nginx image |
| `nginx/conf.d/00-default.conf` | Docker DNS resolver, WebSocket map, rejection of unknown hosts |
| `nginx/conf.d/<domain>.conf` | One file per domain: an HTTP block and an HTTPS proxy block |
| `nginx/snippets/acme.conf` | HTTP block content: ACME challenges, `/healthz`, redirect to HTTPS |
| `nginx/snippets/tls.conf` | TLS protocols and session settings |
| `nginx/snippets/proxy.conf` | Forwarded headers, WebSocket upgrade, timeouts |
| `certbot/deploy-hook.sh` | Reloads the gateway after Certbot renews one of its certificates |
| `deploy.sh` | Validates the configuration and applies it |
| `acme-www/` | Certbot webroot; its contents are not tracked |

## Server checkout

The gateway runs from a checkout of this branch at `/opt/web-gateway`:

```bash
git clone --single-branch --branch web-gateway https://github.com/akva-club/create-ai.git /opt/web-gateway
```

Apply a change:

```bash
cd /opt/web-gateway
git pull --ff-only
./deploy.sh
```

`deploy.sh` checks that the application network exists and validates the Compose
file and the Nginx configuration in a throwaway container. Only then does it install
the Certbot hook, start or update the container and reload Nginx. An invalid
configuration stops the script before the running gateway is touched.

## Certificates

Certbot on the host issues and renews Let's Encrypt certificates with the webroot
method. Its `certbot.timer` renews them, and the deploy hook reloads Nginx. Each
renewal configuration in `/etc/letsencrypt/renewal/` uses
`/opt/web-gateway/acme-www` as its webroot.

Check renewal without changing anything:

```bash
certbot renew --dry-run --no-random-sleep-on-renew
```

## Adding a domain

1. Point the domain's DNS `A` record at the server.
2. Add `nginx/conf.d/<domain>.conf` with only the HTTP block that includes
   `snippets/acme.conf`, then run `./deploy.sh`.
3. Issue the certificate:

   ```bash
   certbot certonly --webroot -w /opt/web-gateway/acme-www -d <domain> --key-type ecdsa
   ```

4. Mount `/etc/letsencrypt/live/<domain>` and `/etc/letsencrypt/archive/<domain>` in
   `compose.yaml`, and add the lineage to `certbot/deploy-hook.sh`.
5. Add the HTTPS block with its upstream, then run `./deploy.sh` again.
