# Run GO TO TRENDS locally

Run commands from the repository root on macOS or Linux. The launch scripts
use Bash, Python 3 and Docker Compose v2 with `--wait` support. Docker builds
the web and browser images. The frontend image includes Node for its build.

## Start the API

```sh
./setup.sh
./start.sh
curl -fsS http://127.0.0.1:8000/api/health/
```

Expect `{"status":"OK","database":"CONNECTED"}`. This verifies Django and
PostgreSQL. You can reach this point without OAuth credentials, model inference
or a TikTok provider account.

[Setup](../scripts/backend.py) creates a private `.env` from
[the template](../.env.example) if absent, generates a database password for
a new configuration, fills missing Django and user settings, builds images,
checks Django and applies migrations. Startup checks that migrations are
current and starts the seven [backend services](architecture.md#runtime).
Run setup again after changes to backend code, dependencies or migrations.

Keep `.env` private. If a database already exists, preserve its original
credentials and `DJANGO_SECRET_KEY`. Replacing the password in a file will
not change the password inside PostgreSQL.

## Connect a local frontend to the local API

The [frontend Compose file](../compose.frontend.yaml) joins the default
backend network `akva-club_default`. Start the backend first. For the default
local OAuth and CSRF origins, use port 5173 and leave Vite stopped.

```sh
export FRONTEND_IMAGE=go-to-trends-local
export FRONTEND_PORT=5173
docker build -f frontend/Dockerfile -t "$FRONTEND_IMAGE" .
docker compose -f compose.frontend.yaml up -d --wait
curl -fsS http://127.0.0.1:5173/healthz
curl -fsS http://127.0.0.1:5173/api/health/
```

Open [the board](http://127.0.0.1:5173/). The first check returns `ok` from
Nginx. The second reaches the local API through Nginx. Rebuild and repeat
`up` for frontend changes. Keep both exported values for later Compose commands.

**Vite uses the public deployment.** The [development proxy](../frontend/vite.config.ts)
forwards `/api` to `https://tiktok.akva.club`, including writes and paid
requests. Starting Docker locally leaves that target unchanged. For UI work
against that deployment, use Node 24 or newer and the [frontend instructions](../frontend/README.md).

## Enable features as needed

Edit the root `.env` and run `docker compose up -d --wait web` to load changed
settings. Keep provider credentials on the server.

| Feature | Configuration |
| --- | --- |
| Local text generation | `LLM_PROVIDER=ollama`, `OLLAMA_BASE_URL=http://host.docker.internal:11434`, `OLLAMA_MODEL=qwen3:4b`. Start Ollama on the host and install the selected model with `ollama pull qwen3:4b`. Check that the host service is reachable from Docker. |
| Claude text generation | `LLM_PROVIDER=claude`, `ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL`. The selected model must accept the [client's structured output and adaptive thinking settings](../backend/core/integrations/claude.py). |
| Creator, trend and other TikTok lookups | Supply `SCRAPECREATORS_API_KEYS` and set [credit limits](creators.md#check-available-credits) before the first search. |
| Song processing and scene generation | Configure the same private `VIDEO_WORKER_TOKEN` on the server and [external video worker](../infrastructure/video-worker/README.md). Check the worker's destination before starting it. |

**Why the demo uses Claude.** The live deployment sets `LLM_PROVIDER=claude`
with `claude-haiku-5-5` instead of the local `qwen3:4b`. The server has no
GPU and too little capacity to run Qwen at a usable speed. Claude's reliable
structured output also sped up development. Qwen through Ollama remains
supported for local runs, within the limit below.

**Video generation is local.** Clips come from LTX-Video 0.9.8 distilled
in ComfyUI, and lyrics from Whisper `turbo`. Both run on a separate PC with an
NVIDIA RTX 3080 Ti, not on the server. See the
[video worker](../infrastructure/video-worker/README.md) for setup.

**Video model limit.** The [Ollama client](../backend/core/integrations/ollama.py)
caps output at 900 tokens. [Templates](../backend/core/videos/templates.py)
request 1,500 and [lyric matching](../backend/core/videos/lyrics.py) requests
1,200. With this configuration Ollama rejects both requests before inference.
For these operations select a compatible Claude model. Switching providers
is explicit and can incur model charges.

## Configure Google sign-in

Google is optional. Guests have full access to the configured campaign
tools. On a successful Google login, the server transfers projects, chats,
uploads and browser jobs from the current guest session to the account.

1. Keep `AUTH_BACKEND_ORIGIN=http://127.0.0.1:8000` and
   `AUTH_FRONTEND_ORIGIN=http://127.0.0.1:5173`. Leave `AUTH_COOKIE_DOMAIN`
   empty for this single host. Use `127.0.0.1` consistently.
2. Register `http://127.0.0.1:8000/api/session/google/callback/` as the redirect
   URI of a Google OAuth web client. Set `GOOGLE_CLIENT_ID` and
   `GOOGLE_CLIENT_SECRET` in `.env`.
3. Recreate the web service and read `GET /api/session/`. A true
   `providers.google` flag means the two settings are present. Verify the
   actual callback with an authorized Google account.

The browser posts a CSRF-protected form to the returned `authOrigin`.
The server uses PKCE and requires a verified email. A first successful
sign-in creates an account. Returning users are recognized by their Google
identity. Email matches alone cannot link accounts. The server keeps the
Django session and discards provider tokens.

## Stop and restart

```sh
docker compose -f compose.frontend.yaml stop
docker compose stop
```

Use `./start.sh` and the frontend `up` command to resume. Preserve `data/` and
the broker volume. See [testing](testing.md) and [recovery](deployment.md#diagnose-a-failure).
