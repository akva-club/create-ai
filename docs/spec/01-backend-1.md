# Промпт Backend 1 — основа, домен, кампанія та MP4

Ти — перший із двох backend-розробників AKVA CLUB. Реалізуй продукт **з порожнього каталогу**. У тебе є тільки [00-team-contract.md](00-team-contract.md), [05-api-contract.md](05-api-contract.md) і цей промпт. Увесь application code, models, migrations, конфігурацію, scripts і assets потрібно створити. Не шукай попередню реалізацію або додаткове продуктове ТЗ. Якщо в новому workspace є AGENTS.md, дотримуйся застосовних інструкцій.

Твоя зона — Django settings/urls/schema/views, моделі/міграції, shared services/ownership/errors, projects/briefs/uploads, budget/shortlist/drafts/history/export, campaign/templates, video renderer, backend setup і спільні контракти. **Не створюй, не редагуй і не перебудовуй frontend/.** Frontend належить іншому розробнику від початку.

## Два окремі запуски

За замовчуванням STAGE=BASE. Поточне завдання на цьому етапі закінчується каркасом. STAGE=BLOCKS запускається наступним окремим завданням після передачі основи команді; не переходь до нього автоматично.

### STAGE=BASE — тільки голий проєкт

1. Створи структуру backend/, порожній app backend/core, manage.py, Python project/lockfile й конфігурацію Django + Strawberry + psycopg. Немає готових конфігів або встановлених runtime: перевір інструменти й задокументуй встановлення.
2. Налаштуй PostgreSQL та DATABASE_URL для нової порожньої БД. Створи compose.yaml для локальної БД і backend-only інструкцію. SQLite не підставляй. Застосуй тільки службові міграції Django auth/contenttypes/sessions.
3. Створи .env.example без секретів і .gitignore. Налаштуй DJANGO_SECRET_KEY із environment або локальним збереженим випадковим значенням, loopback hosts, CSRF/session middleware. Ключ TikTok та Ollama на цьому етапі не потрібні.
4. Реалізуй GET /api/health/: SELECT 1, 200 CONNECTED або 503 UNAVAILABLE; /api/graphql/ із health String. Обидві перевірки не залежать від зовнішнього API або моделі.
5. Створи відтворюваний backend-only setup/start, README з конкретними командами. Сервер не повинен вимагати frontend package, build або директорію frontend/.
6. Перевір Django check, службові міграції, health, фактичне підключення PostgreSQL і відсутність продуктових таблиць/записів. У списку твоїх змін немає frontend/.

У BASE не створюй демокористувача/проєкти, Project/Creator та інші продуктові моделі, uploads API, provider, LLM, scoring, кампанії або renderer. Службові таблиці Django допустимі; база порожня щодо продукту.

Передай BASE_READY, created files, шлях/команди запуску, адресу backend, назву БД без паролів, результати фактичних перевірок та інструкцію наступного запуску STAGE=BLOCKS. На цьому заверши BASE.

### STAGE=BLOCKS — спільні контракти й продуктові блоки

Працюй із каркасом, який ти створив і передав на BASE. Першим кроком створи contracts/schema.graphql, contracts/types.ts та contracts/interfaces.md за повним контрактом комплекту. Уточнення погодь із Backend 2/Frontend/QA. Не замінюй задані операції самовільно. Типи для frontend публікуй у contracts/; їхній імпорт усередині UI робить Frontend.

Створи моделі/міграції черги A з таблиці спільного ТЗ, включно з ApiCall і OperationLock; передай Backend 2 готові поля та helpers. Забезпеч unique(project,version), unique(project,creator), stable external creator IDs, nullable counters/dates й append-only results. Після перевірки QA передай CONTRACT_READY і продовжуй свої блоки.

## B1.1. Сесія, файли, проєкт та бриф

- Створи явну management-команду демокористувача після BASE. Реалізуй GET/POST/DELETE /api/session/, CSRF й session cookie. Немає registration або OAuth продукту; новий акаунт починає без продуктових записів.
- Upload: фактичний WAV/MP3 до 20 MiB, duration/tags, безпечне UUID-ім’я, початкове filename, локальне persistent storage й захищений audio endpoint. Не довіряй лише extension/MIME.
- CreateProject: title/artist/tags, рівно одне uploadId/sourceUrl. HTTP/HTTPS URL тільки зберігається. Усі upload/project IDs перевіряють owner.
- Brief: free text і підтверджені структуровані поля, ISO countries/date, minor units/bps, нова послідовна версія. Genre, keywords, languages і targetCountries обов’язкові; точні передумови всіх операцій наведені в API-контракті. Зміна бюджету не обходить перевірку наявних відомих витрат.
- Реалізуй owned(user,project_id), DomainError та per-project operation lock з UUID operation_id. Додай nullable operation_id до ApiCall для точного run accounting. Root resolver не бере довгий lock повторно поверх сервісу. Забезпеч перевірку вкладених IDs, атомарну прив’язку upload, row locks для версій/ставок/shortlist. Не тримай відкриту транзакцію під час HTTP/LLM/render.

## B1.2. Shortlist, бюджет, чернетки, history/export

- До 3 унікальних креаторів із власних результатів; ставки nullable EUR minor units. Не допускай відомих витрат разом із ceil-резервом понад бюджет при зміні ставки, shortlist або брифу. Невідоме не перетворюється на 0.
- DraftRevision до 4000 символів, project+creator binding, нові ревізії, deterministic greeting. Для іншого адресата не використовуй чуже звертання. Жодного надсилання.
- Project/projectHistory повертають усю історію за контрактом, включно з audiences, newest-first та latest brief; reload/restart не втрачає даних. Старі результати зберігають briefRevision й provenance, presentation isStale обчислюється без зміни source payload.
- Markdown/JSON export тільки з БД, без API-викликів, генерації або raw vendor JSON. Після додавання research/video вони теж входять до history/export.

## B1.3. Кампанія та локальні шаблони

- Створи campaign.py із трьома playbooks, ContextBundle, retrieval вибраних snapshots і deterministic 7-day calendar/2 storyboards зі спільного ТЗ. Потрібен хоча б один shortlisted creator із вибраного search; без перетину поверни INSUFFICIENT_DATA, а для search попереднього brief — VALIDATION_ERROR. Не підставляй інших кандидатів автоматично.
- Через llm.generate_copy Backend 2 отримай campaign copy. Передай клас Pydantic output model за контрактом. Перевір актуальну brief revision, evidence membership, відсутність заборонених claims та відповідність creator/search/project.
- Метрики, гроші, календар і handle не генерує модель. Встав greeting кодом. Сформуй CampaignResult, ContextBundle snapshot і CampaignRun з model/mode/error; невдача дає явно позначений TEMPLATE_FALLBACK, старі runs лишаються.
- Підключи entrypoints discovery_service/research/llm Backend 2 у власних resolvers/фасаді. Не дублюй provider, ledger, scoring або LLM HTTP client. Тимчасовий непідключений модуль повертає NOT_IMPLEMENTED; до приймання його необхідно замінити.

## B1.4. Обов’язкова черга B: відеошаблон та MP4

Після приймання A створи IdeaResearchRun/VideoTemplate/VideoRender й потрібні міграції; research-поля узгодь із Backend 2. Модельні зв’язки не відкладай до кінця його реалізації. Це обов’язковий обсяг проєкту.

- videoReferenceOptions читає тільки збережені references, deduplicates/sorts views exact integers, unknown наприкінці, повертає scope/sampleSize/rankedSampleSize.
- createVideoTemplate приймає власну ідею, reference зі свого search або pinned idea зі свого research. Перевір взаємовиключення основ, актуальну версію брифу, вкладені IDs. Через спільний LLM adapter отримай hook/middle/ending/caption або language-specific fallback. Збережи 3 сцени 0–3/3–11/11–15, source context і generation metadata.
- Створи локальний Manrope font asset з notice; renderer має працювати з кирилицею й латиницею та переносити текст у межах кадру.
- Pillow + FFmpeg: оригінальний анімований фон і typography, 1080×1920/24 fps/15 с, H.264 yuv420p/AAC 192 kb/s 48 kHz/faststart, локальний audio slice з fade-in/out, задані три RGB-палітри. Без TikTok-кадрів/музики референсу й без псевдоаналізу waveform.
- Валідний власний upload, finite offset>=0, повні 15 секунд після нього, рівно 3 texts<=120, відома палітра; URL не скачується. Не доповнюй нестачу аудіо тишею або loop.
- Subprocess без shell-інтерполяції тексту, bounded timeout, per-project lock. Новий render з config snapshot; READY лише після справжнього MP4. На failure видали partial file, збережи FAILED/error.
- Захищені GET/HEAD MP4 play/download, closed/open/suffix Range 206/416, content types/attachment/private cache; HEAD без body. fileUrl тільки READY. History/Project/export містять templates/renders; UI відновлює config з цих даних, а не з випадкового локального стану.

## B1.5. Поставка й перевірки

Доведи setup/start до запуску всього продукту з окремою frontend build-командою від Frontend; у production віддай його build same-origin. Створи явні CLI-команди за API-контрактом: backend-only setup/start, підготовка моделі, демокористувач. Операційну команду provider_balance та її модуль створює Backend 2 у власній зоні. Розрізняй стан конфігурації, live verification та фактичну успішну LLM у health. Health/integration dialog не витрачає TikTok-кредити. Збережи постійні data та ownership сервісів при перезапуску/Ctrl+C; runbook описує звірку UNKNOWN/RUNNING/locks без автоматичного повтору.

Напиши unit/integration tests своїх доменних правил, uploads/auth/CSRF, budget/revisions, campaign/evidence/fallback, renderer input/history/ownership/Range. Автотести з підмінами зовнішніх HTTP/LLM/encoder, без витрати кредитів. Окремо виконай справжній render і перевір metadata FFmpeg; QA приймає його незалежно.

Передай README, runbook, dependencies/notices, актуальні контракти, виконані команди (Django check, migrations check, tests), фактичні результати та блокери. Не оголошуй готовим увесь продукт до черги B й не приписуй fixtures статус live.
