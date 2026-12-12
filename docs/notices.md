# Dependencies and fixtures

Runtime dependencies are installed from `uv.lock`; third-party source distributions
are not copied into the repository. Exact versions and hashes are recorded in the
lockfile, and installed distributions include their license notices.

| Dependency | Purpose | Upstream |
| --- | --- | --- |
| Django | HTTP, sessions, CSRF, ORM, migrations | https://github.com/django/django |
| django-allauth | Google and Apple OAuth validation and identity persistence | https://github.com/pennersr/django-allauth |
| Strawberry GraphQL | Typed GraphQL schema and transport | https://github.com/strawberry-graphql/strawberry |
| Uvicorn | Container ASGI and WebSocket server | https://uvicorn.dev/ |
| Channels | Session-authenticated WebSocket routing | https://github.com/django/channels |
| Celery | Durable worker task transport | https://github.com/celery/celery |
| Playwright | Chromium lifecycle and page extraction | https://github.com/microsoft/playwright |
| Redis | Separate broker and ephemeral frame storage | https://redis.io/ |
| psycopg | PostgreSQL driver | https://github.com/psycopg/psycopg |
| dj-database-url | Database configuration parsing | https://github.com/jazzband/dj-database-url |
| Pydantic | Structured generation contracts | https://github.com/pydantic/pydantic |
| Mutagen | Audio inspection and metadata | https://github.com/quodlibet/mutagen |
| PostgreSQL | Persistent database | https://www.postgresql.org/ |
| uv | Reproducible dependency installation | https://github.com/astral-sh/uv |
| Ruff | Source lint and formatting | https://github.com/astral-sh/ruff |

WAV fixtures are generated in memory. The MP3 fixture contains locally generated
silence and test metadata; its provenance is documented in
[the fixture notice](../backend/core/tests/fixtures/README.md).
Ollama and its model are separately configured runtime dependencies, not bundled assets.

`infrastructure/chromium-seccomp.json` is derived from Playwright v1.66.0's
`utils/docker/seccomp_profile.json` under the Apache 2.0 license. Its first allowlist
also permits `chroot`: Chromium requires it inside its unprivileged user namespace,
while the container drops all capabilities. Kernel capability checks still apply;
this does not grant container-level `CAP_SYS_CHROOT`. The upstream license is in
`infrastructure/LICENSE.playwright`. Chromium binaries are installed explicitly
during the browser image build and carry their upstream notices.
