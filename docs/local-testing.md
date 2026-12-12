# Local frontend, backend, and Qwen

## Services

Keep the backend in Docker with PostgreSQL:

```bash
./setup.sh
./start.sh
```

Run the existing frontend with Node 24 or newer. These commands do not change its
source code:

```bash
cd frontend
npm ci
npm run dev
```

Vite listens on `http://127.0.0.1:5173` and proxies `/api/` to the Docker API at
`http://127.0.0.1:8000`. Use the same hostname for both. Configure real Google or
Apple credentials using [the authentication setup guide](social-auth-setup.md).
The UI disables providers whose required configuration is missing.

## Ollama and Qwen

On an Apple Silicon Mac, run Ollama on the host to use its GPU. The application
still runs in Docker. Install the Ollama runtime and explicitly download the model:

```bash
brew install ollama
OLLAMA_HOST=127.0.0.1:11434 OLLAMA_FLASH_ATTENTION=1 OLLAMA_KV_CACHE_TYPE=q8_0 OLLAMA_NUM_PARALLEL=1 OLLAMA_MAX_LOADED_MODELS=1 ollama serve
```

In another terminal:

```bash
ollama pull qwen3:4b
ollama list
```

The configured `qwen3:4b` model is approximately 2.5 GB on disk. Keep the existing
`.env` values for the Docker-to-host connection:

```dotenv
OLLAMA_BASE_URL=http://host.docker.internal:11434
OLLAMA_MODEL=qwen3:4b
```

The host API is at `http://127.0.0.1:11434`. Backend health checks never download a
model or trigger inference. To perform an intentional, real model smoke request:

```bash
curl --fail-with-body --max-time 120 http://127.0.0.1:11434/api/chat \
  -H 'Content-Type: application/json' \
  -d '{"model":"qwen3:4b","stream":false,"think":false,"messages":[{"role":"user","content":"Reply in English with one short sentence confirming readiness."}],"options":{"num_predict":40,"temperature":0}}'
```

The smoke request proves model availability, not a complete campaign result.
Campaign generation additionally requires a real authenticated account, a saved
project, a valid brief, and the domain's required creator evidence. It does not
substitute test data or another model when dependencies are unavailable.

Inspect the current processes and stop only the intended service when needed:

```bash
docker compose ps
lsof -nP -iTCP:5173 -iTCP:8000 -iTCP:11434 -sTCP:LISTEN
docker compose stop
```

Stop foreground Vite or Ollama with Ctrl-C in its terminal. Model files remain in
`~/.ollama/models`; database and upload files remain under the project's `data/`.
