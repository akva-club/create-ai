FROM ghcr.io/astral-sh/uv:0.13.14@sha256:c27ad011934a5ce853963fef628d402706dac38f6621bf9ccdae416e8fb225e8 AS uv

FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS dependencies
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev

FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS application-base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/app/.venv/bin:$PATH"
WORKDIR /app
RUN groupadd --gid 1000 app && useradd --uid 1000 --gid app --create-home app \
    && mkdir -p /app/data/uploads && chown -R app:app /app
COPY --from=dependencies /app/.venv /app/.venv

FROM application-base AS chromium
USER root
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
    && playwright install --with-deps chromium && chmod -R a+rX /ms-playwright \
    && rm -rf /var/lib/apt/lists/*

FROM application-base AS runtime
# ffmpeg renders card videos; DejaVu covers Cyrillic and Romanian diacritics in scene text.
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
COPY --chown=app:app manage.py ./
COPY --chown=app:app backend ./backend
COPY --chown=app:app contracts ./contracts
COPY --chown=app:app scripts ./scripts
USER app
EXPOSE 8000
CMD ["uvicorn", "backend.asgi:application", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--ws-max-size", "16384", "--ws-max-queue", "2", "--timeout-graceful-shutdown", "15", "--no-proxy-headers"]


FROM chromium AS browser
COPY --chown=app:app manage.py ./
COPY --chown=app:app backend ./backend
COPY --chown=app:app contracts ./contracts
COPY --chown=app:app scripts ./scripts
USER app
CMD ["celery", "-A", "backend.queue:app", "worker", "--queues", "browser", "--concurrency", "1", "--loglevel", "INFO", "--without-gossip", "--without-mingle"]
