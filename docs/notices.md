# Залежності та джерела BASE

Application code створено в цьому репозиторії за трьома наданими специфікаціями за допомогою AI (Codex). Сторонні UI-компоненти, шрифти, зображення, аудіо та моделі в BASE не завантажувалися й не включені. Надані специфікації збережені в `docs/spec/`.

Runtime packages установлюються окремо через `uv.lock`; вихідний код сторонніх бібліотек не копіюється у репозиторій. Їхні license files зберігаються у встановлених distributions. PostgreSQL Docker image задається в Compose за digest. Нижче наведені основні залежності; точний повний граф, версії та hashes — у `uv.lock`.

| Компонент | Призначення | Ліцензія / upstream |
| --- | --- | --- |
| Django 5.2 | HTTP, sessions, CSRF, migrations | BSD-3-Clause, [Django](https://github.com/django/django/blob/stable/5.2.x/LICENSE) |
| Strawberry GraphQL | GraphQL schema/view | MIT, [Strawberry](https://github.com/strawberry-graphql/strawberry/blob/main/LICENSE) |
| psycopg / psycopg-binary | PostgreSQL driver | LGPL-3.0, [psycopg](https://github.com/psycopg/psycopg/blob/master/LICENSE.txt); binary package також містить notices для bundled libraries |
| python-dotenv | Читання local environment | BSD-3-Clause, [python-dotenv](https://github.com/theskumar/python-dotenv/blob/main/LICENSE) |
| dj-database-url | Розбір DATABASE_URL | BSD-3-Clause, [dj-database-url](https://github.com/jazzband/dj-database-url/blob/master/LICENSE) |
| PostgreSQL 17 | Локальна persistent БД | PostgreSQL License, [PostgreSQL](https://www.postgresql.org/about/licence/) |
| uv | Локальний setup/lock | MIT або Apache-2.0, [uv](https://github.com/astral-sh/uv) |
| Ruff | Development lint/format | MIT, [Ruff](https://github.com/astral-sh/ruff/blob/main/LICENSE) |

Використана документація: [Django 5.2 install](https://docs.djangoproject.com/en/5.2/intro/install/), [Strawberry Django integration](https://strawberry.rocks/docs/integrations/django), [uv lock/sync](https://docs.astral.sh/uv/concepts/projects/sync/), [PostgreSQL macOS packages](https://www.postgresql.org/download/macosx/), [Postgres.app downloads](https://postgresapp.com/downloads.html). CSRF у нашій інтеграції збережено відповідно до контракту; `csrf_exempt` із прикладів документації не використовується.
