# BASE: запуск і відновлення

## Недоступна БД

Перевірте `docker info`, `docker compose ps` і `docker compose logs --tail 50 postgres`. Після явного `docker compose up -d --wait postgres` повторіть GET health і `.venv/bin/python scripts/verify_base.py`. Старт перевіряє наявність runtime; якщо image відсутній, запустіть setup. У режимі `local` перевірте PostgreSQL 17 binaries і `.local/postgres.log`. Не використовуйте PostgreSQL іншої major-версії для цього PGDATA.

Health повертає 503 з коротким повідомленням без credentials або traceback. Він не виконує міграції й не створює дані. Неправильний `DATABASE_URL` виправляється в ignored `.env`, після чого backend перезапускається. Для Docker пароль `.env` має відповідати паролю вже створеного кластера: зміна environment не змінює пароль у збереженій БД.

## Зайнятий порт

```bash
lsof -nP -iTCP:8000 -iTCP:55432 -sTCP:LISTEN
```

З'ясуйте, хто запустив процес. Наші скрипти не завершують процеси за номером порту. Повторний `start.sh` на зайнятому 8000 завершується з поясненням. Для іншої окремо керованої БД задайте `DATABASE_URL` і режим `external`.

## Зупинка та повторний запуск

`Ctrl+C`/SIGTERM зупиняє лише дочірній Django server поточного запуску і БД, якщо саме цей `start.sh` її підняв. БД, залишена setup або запущена раніше, лишається працювати. Для її явної зупинки: `docker compose stop postgres`; native — `pg_ctl -D data/postgres/local -m fast -w stop`. Не видаляйте `data/` для звичайного перезапуску.

Setup залишає кластер працювати навіть якщо пізніша перевірка міграцій не пройшла: це дозволяє прочитати журнал і виправити конфігурацію. Він не створює demo user або seed. Повторний setup не змінює `.env` і збережений Django key; явний `--database` змінює лише обраний режим у `.env`.

## Міграції або Python environment

```bash
./setup.sh --backend-only
.venv/bin/python manage.py showmigrations
.venv/bin/python manage.py migrate --check
```

Не змінюйте lockfile для звичайного запуску. При пошкодженій `.venv` перемістіть її в окремий ignored backup-каталог і повторіть setup. `.local/tooling` містить лише локальну інсталяцію uv. Production deploy, HTTPS, backup/restore продукту та модель не входять у BASE.

## Дані й секрети

Не комітьте `.env`, `.local/`, `data/` чи журнали. Без `DJANGO_SECRET_KEY` використовується випадковий ключ `.local/django-secret-key`; не видаляйте його при перезапуску. Власний ключ environment має пріоритет. Для HTTPS cookie-політику потрібно налаштувати окремо; `DJANGO_COOKIE_SECURE=1` призначений для HTTPS, не для поточного HTTP.

У BASE немає платних викликів, ledger, RUNNING runs або operation locks. Під час `STAGE=BLOCKS` цей runbook слід доповнити звіркою UNKNOWN/RUNNING/locks; автоматичних повторів платних дій додавати не можна.
