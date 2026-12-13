# Dependencies and fixtures

The [Python lockfile](../uv.lock) and [frontend lockfile](../frontend/package-lock.json)
record package versions and integrity information. The [web image](../Dockerfile)
also installs FFmpeg and DejaVu fonts for video rendering. The
[frontend image](../frontend/Dockerfile) serves compiled assets with Nginx.

| Dependency | Purpose | Upstream |
| --- | --- | --- |
| Django | HTTP, sessions, CSRF, ORM, migrations | https://github.com/django/django |
| django-allauth | Google OAuth validation and identity persistence | https://github.com/pennersr/django-allauth |
| Strawberry GraphQL | Typed GraphQL schema and transport | https://github.com/strawberry-graphql/strawberry |
| Uvicorn | Container ASGI and WebSocket server | https://uvicorn.dev/ |
| Channels | Session-authenticated WebSocket routing | https://github.com/django/channels |
| Celery | Durable worker task transport | https://github.com/celery/celery |
| Playwright | Chromium lifecycle and page extraction | https://github.com/microsoft/playwright |
| Redis | Separate broker and ephemeral frame storage | https://redis.io/ |
| psycopg | PostgreSQL driver | https://github.com/psycopg/psycopg |
| dj-database-url | Database configuration parsing | https://github.com/jazzband/dj-database-url |
| Pydantic | Structured generation contracts | https://github.com/pydantic/pydantic |
| Anthropic Python SDK | Structured Claude requests | https://github.com/anthropics/anthropic-sdk-python |
| Mutagen | Audio inspection and metadata | https://github.com/quodlibet/mutagen |
| PostgreSQL | Persistent database | https://www.postgresql.org/ |
| uv | Reproducible dependency installation | https://github.com/astral-sh/uv |
| Ruff | Source lint and formatting | https://github.com/astral-sh/ruff |

## Test fixtures and bundled assets

The tests generate WAV audio. The [MP3 fixture](../backend/core/tests/fixtures/README.md)
contains locally generated silence and test tags. The [ScrapeCreators fixtures](../backend/core/tests/fixtures/scrapecreators/README.md)
use synthetic accounts and posts. The country flags retain their
[MIT license](../frontend/public/flags/LICENSE).

Ollama and its model are configured separately. The [video worker](../infrastructure/video-worker/README.md)
documents its own dependencies, including ComfyUI, Whisper and the LTX-Video
checkpoints.

`infrastructure/chromium-seccomp.json` is derived from Playwright v1.66.0's
`utils/docker/seccomp_profile.json` under the [Apache 2.0 license](../infrastructure/LICENSE.playwright).
Its first allowlist also permits `chroot` for Chromium's unprivileged user
namespace. The container drops all capabilities and kernel checks still apply.
The browser image installs Chromium binaries with their upstream notices.
