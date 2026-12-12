# AKVA CLUB — STAGE=BASE

Backend-only каркас: Python 3.12–3.14, Django 5.2, Strawberry GraphQL, psycopg і PostgreSQL 17. На цьому етапі є лише перевірки стану БД. Продуктові моделі, демокористувач, frontend, TikTok, Ollama та renderer додаються окремим завданням `STAGE=BLOCKS`.

## Запуск з нуля

Потрібні Git, Python 3.12–3.14 із `venv`/`pip` і Docker із Compose v2 (`up --wait`). На macOS можна встановити Python командою `brew install python@3.13`, а Docker Desktop — з [офіційного сайту](https://docs.docker.com/desktop/setup/install/mac-install/). Запустіть Docker Desktop перед setup. Linux: установіть Python, пакет `python3-venv` і Docker Engine із Compose plugin через менеджер пакетів своєї ОС.

З кореня checkout:

```bash
./setup.sh --backend-only
./start.sh --backend-only
```

За потреби явно оберіть інтерпретатор:

```bash
PYTHON_BIN=/opt/homebrew/bin/python3.13 ./setup.sh --backend-only
```

`setup.sh` установлює uv **0.13.14** в `.local/tooling/`, синхронізує `.venv/` з `uv.lock`, створює ignored `.env` із випадковим паролем, піднімає БД, застосовує тільки службові міграції та виконує перевірку BASE. Глобальні Python-пакети й PATH не змінюються. PostgreSQL image зафіксований digest у `compose.yaml`. Повторний setup зберігає наявні `.env`, ключ і дані. Завантаження залежностей та image відбувається лише під час явного setup.

`start.sh` перевіряє PostgreSQL 17 та міграції й запускає Django dev server без autoreload. Звичайний старт не встановлює залежності й не завантажує image, модель або UI. Обидва скрипти працюють і без аргументу `--backend-only`; BASE завжди backend-only.

| Ресурс | Значення |
| --- | --- |
| Backend | `http://127.0.0.1:8000` |
| HTTP health | `GET http://127.0.0.1:8000/api/health/` |
| GraphQL | `POST http://127.0.0.1:8000/api/graphql/` |
| PostgreSQL | `127.0.0.1:55432`, БД `akva_club`, роль `akva` |
| Docker PGDATA | `data/postgres/docker/` |
| Native PGDATA | `data/postgres/local/` |
| Локальний Django key | `.local/django-secret-key`, права `0600` |

Setup залишає БД запущеною. `Ctrl+C` завершує backend і лише ту БД, яку підняв поточний `start.sh`. Уже запущена БД залишається працювати. Процес на зайнятому порту не завершується. Дані зберігаються при зупинці.

Для окремого керування Docker БД:

```bash
docker compose up -d --wait postgres
docker compose stop postgres
```

## Перевірка endpoints

```bash
curl --fail-with-body http://127.0.0.1:8000/api/health/
```

Успіх: HTTP 200 `{"status":"OK","database":"CONNECTED"}`. Недоступна БД: HTTP 503 `{"status":"ERROR","database":"UNAVAILABLE"}`. Health виконує `SELECT 1`; зовнішніх HTTP/генерації немає.

GraphQL у BASE публічний і містить тільки `health: String!`, але POST захищений CSRF. GET health видає `csrftoken`, тому session API для перевірки не потрібен:

```bash
curl -sS -c .local/health-cookies http://127.0.0.1:8000/api/health/
csrf_token=$(awk '$6 == "csrftoken" {print $7}' .local/health-cookies)
curl --fail-with-body -b .local/health-cookies \
  -H "X-CSRFToken: $csrf_token" \
  -H 'Content-Type: application/json' \
  --data '{"query":"{ health }"}' \
  http://127.0.0.1:8000/api/graphql/
```

Успіх: `{"data":{"health":"OK"}}`; недоступна БД: `{"data":{"health":"ERROR"}}`. Клієнт GraphQL повинен також перевіряти `errors`. Без CSRF POST повертає HTTP 403 із `CSRF_FAILED`; GET GraphQL — 405. GraphiQL вимкнено. Session cookies налаштовані як HttpOnly/SameSite=Lax, для локального HTTP `Secure` вимкнено. Допустимі hosts — лише loopback; CORS wildcard відсутній. Майбутній Vite працює через same-origin proxy.

## Native PostgreSQL 17 на macOS arm64 без глобального сервісу

Замість Docker можна використати binaries із [Postgres.app із PostgreSQL 17](https://postgresapp.com/downloads.html). Виберіть саме варіант із версією 17, скопіюйте весь `Postgres.app` із DMG у `.local/Postgres.app`; відкривати GUI, реєструвати launch agent, змінювати `/etc/paths.d` або встановлювати глобальну службу не потрібно. Зберігайте весь bundle разом із бібліотеками. [Postgres.app надає потрібні CLI tools](https://postgresapp.com/documentation/cli-tools.html).

```bash
POSTGRES_BIN="$PWD/.local/Postgres.app/Contents/Versions/17/bin" \
  ./setup.sh --backend-only --database local
```

У generated `.env` установіть абсолютний `POSTGRES_BIN` на той самий каталог, потім:

```bash
./start.sh --backend-only
```

Режим `local` збережеться в `.env`. Setup запускає `initdb` зі SCRAM-паролем, створює `akva_club` і запускає `pg_ctl` з loopback host/портом 55432. Binaries також шукаються в `.local/postgresql/bin`, `/Applications/Postgres.app/Contents/Versions/17/bin` і стандартних Homebrew-каталогах `postgresql@17`. Встановлений PostgreSQL 16/18 не підставляється.

Альтернатива за наявності Homebrew: явно `brew install postgresql@17` і `./setup.sh --backend-only --database local`; команда `brew services` не потрібна. Журнал native БД: `.local/postgres.log`. Для ручної зупинки використайте власний `POSTGRES_BIN`:

```bash
"$POSTGRES_BIN/pg_ctl" -D "$PWD/data/postgres/local" -m fast -w stop
```

Docker і native кластери мають різні PGDATA. Перед перемиканням зупиніть попередній кластер, щоб звільнити порт 55432.

Власну окремо керовану порожню PostgreSQL 17 можна підключити через `.env` (`DATABASE_URL`) та `./setup.sh --backend-only --database external`. Скрипти не запускають і не зупиняють external БД. Для Django integration tests роль повинна мати право `CREATEDB`.

## Перевірки

Поки БД працює:

```bash
.venv/bin/python manage.py check
.venv/bin/python manage.py migrate --check
.venv/bin/python manage.py makemigrations --check --dry-run
.venv/bin/python manage.py test backend.core.tests --verbosity 2
.venv/bin/python scripts/verify_base.py
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.local/tooling/bin/uv lock --check
```

Integration test створює та видаляє окрему `test_akva_club`; основні дані не змінюються. Решта тестів підміняє тільки локальну DB boundary для перевірки failure/CSRF. Автотести не використовують TikTok/Ollama й не витрачають API-кредити.

`verify_base.py` читає реальну БД, перевіряє точний набір 9 службових таблиць, лише міграції auth/contenttypes/sessions, відсутність core models, користувачів/груп/сесій, HTTP та GraphQL health. Системні content types і permissions, створені службовими міграціями, допустимі. Скрипт призначений для BASE і свідомо перестане проходити після додавання продуктових моделей.

Фактичні результати: [BASE verification](docs/base-verification.md). Відновлення й зупинка: [runbook](docs/runbook.md). Залежності, джерела та AI: [notices](docs/notices.md).

## Передача наступного етапу

Надані вихідні матеріали збережено без змін у [docs/spec/](docs/spec/00-team-contract.md): `00-team-contract.md`, `01-backend-1.md`, `05-api-contract.md`. Інші промпти комплекту не надавалися. Створені файли перелічено у [BASE verification](docs/base-verification.md).

Наступне окреме завдання: **`STAGE=BLOCKS`, Backend 1**, за [промптом](docs/spec/01-backend-1.md) і [контрактом](docs/spec/05-api-contract.md). Перший крок — `contracts/schema.graphql`, `contracts/types.ts`, `contracts/interfaces.md`, потім моделі/міграції черги A та `CONTRACT_READY`. `STAGE` описує етап роботи, а не runtime-перемикач; встановлення змінної не створює продуктовий API. Поточний BASE запуск на цьому завершений.
