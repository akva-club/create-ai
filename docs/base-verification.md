# BASE_READY — перевірка основи

Дата: 2026-12-12, Europe/Kyiv. Етап: **STAGE=BASE, Backend 1**. Це приймання каркаса; продуктові черги A/B ще не реалізовані.

Середовище фактичної перевірки: macOS arm64, Python 3.13.1, Docker 27.4.0, Compose 2.31.0. За `uv.lock`: Django 5.2.20, Strawberry 0.345.3, psycopg 3.3.10. Реальна БД: **akva_club**, PostgreSQL **17.12**, `127.0.0.1:55432`. Паролі й локальний Django key у звіт не включені.

| Перевірка | Фактичний результат |
| --- | --- |
| `./setup.sh --backend-only` | PASS, runtime/dependencies установлені локально, PostgreSQL піднятий через Compose |
| Повторний setup | PASS, `.env` і збережений key не змінилися, обидва мають права `0600` |
| `manage.py check` | PASS, 0 issues |
| `manage.py migrate --check` | PASS |
| `manage.py makemigrations --check --dry-run` | PASS, немає продуктових міграцій |
| Міграції | Лише 12 auth + 2 contenttypes + 1 sessions; core без міграцій |
| `SELECT 1`, `current_database()`, server version | PASS, реальний PostgreSQL 17.12 / akva_club |
| Службові таблиці | Рівно 9, перелік нижче |
| Продуктові моделі/таблиці | 0 |
| Користувачі, групи, сесії | 0 / 0 / 0; demo та seed не створені |
| `manage.py test backend.core.tests` | PASS, **13 tests**, тимчасова test DB видалена |
| `scripts/verify_base.py` | PASS, BASE_READY |
| HTTP GET health через запущений server | 200, `status=OK`, `database=CONNECTED` |
| HTTP health після справжньої зупинки PostgreSQL | 503, `status=ERROR`, `database=UNAVAILABLE`; traceback/credentials відсутні |
| POST GraphQL health через HTTP із CSRF | 200, `data.health=OK` |
| GraphQL health при DB failure | `data.health=ERROR`, unit test із підміною DB boundary |
| POST без CSRF / untrusted Origin | 403, `CSRF_FAILED` |
| Некоректний JSON, null/list envelope, неправильні типи query/variables/operationName | 400, `VALIDATION_ERROR`; перевірено тестом та HTTP smoke |
| GraphQL syntax/validation errors | `errors` у JSON, без traceback клієнту |
| GET GraphQL / невідомий product route | 405 / 404 |
| Повторний start на зайнятому 8000 | Відмова з повідомленням; попередній server продовжив працювати |
| Швидкий restart server | PASS; порт перевіряється з SO_REUSEADDR |
| Ctrl+C з уже запущеною setup-БД | Зупинився лише Django; БД продовжила працювати |
| Ctrl+C, коли start сам підняв зупинену БД | Django і цей PostgreSQL зупинилися, дані збереглися |
| `DATABASE_URL=sqlite:///db.sqlite3` | Конфігурація відхилена, файл SQLite не створений |
| Native mode за відсутності PostgreSQL 17 binaries | Зрозуміла відмова, встановлений PostgreSQL 16 не підставлено |
| `ruff check`, `ruff format --check` | PASS |
| `uv lock --check`, `bash -n`, `docker compose config --quiet` | PASS |
| Git scope | `frontend/` відсутній; секрети, дані й runtime виключені з Git |

Службові таблиці: `auth_group`, `auth_group_permissions`, `auth_permission`, `auth_user`, `auth_user_groups`, `auth_user_user_permissions`, `django_content_type`, `django_migrations`, `django_session`. Службові permissions/content types не є продуктовими записами.

## Створені файли

| Група | Файли |
| --- | --- |
| Root | `.gitignore`, `.env.example`, `pyproject.toml`, `uv.lock`, `compose.yaml`, `manage.py`, `setup.sh`, `start.sh`, `README.md` |
| Django project | `backend/__init__.py`, `settings.py`, `urls.py`, `wsgi.py`, `asgi.py` |
| Порожній core app і health | `backend/core/__init__.py`, `apps.py`, `models.py`, `database.py`, `schema.py`, `views.py`, `migrations/__init__.py` |
| Автотести | `backend/core/tests/__init__.py`, `test_health.py` |
| Runtime/acceptance helpers | `scripts/backend.py`, `scripts/verify_base.py` |
| Документація | `docs/base-verification.md`, `docs/runbook.md`, `docs/notices.md` |
| Надані специфікації | `docs/spec/00-team-contract.md`, `docs/spec/01-backend-1.md`, `docs/spec/05-api-contract.md` |

Локально також створюються ignored `.env`, `.venv/`, `.local/` і `data/postgres/docker/`. Вони не входять у коміт.

## Межі перевірки та передача

Повний позитивний native macOS запуск не виконувався: PostgreSQL 17 binaries для нього не встановлювалися. Підготовлено local `initdb`/`pg_ctl` шлях та інструкцію з Postgres.app; реально прийнятий варіант запуску — Docker PostgreSQL 17. Python 3.12/3.14 і Linux окремо не проганялися.

TikTok, Ollama, кампанії, uploads, MP4 та UI не запускаються й не заявляються перевіреними в BASE. Зовнішні API-кредити не витрачалися. Наступний запуск — окреме завдання **STAGE=BLOCKS** за збереженим контрактом; runtime setting цього не реалізує.

## Короткий BASE demo checklist

1. `./setup.sh --backend-only`: показати BASE_READY та лише службові міграції.
2. `./start.sh --backend-only`: GET `/api/health/`, POST GraphQL `{ health }` із CSRF за README.
3. Показати 403 без CSRF і 503 після явної зупинки лише цієї PostgreSQL; відновити БД.
4. `scripts/verify_base.py`: 9 таблиць, 0 product models/users/sessions. Показати тести й зупинку без видалення даних.
