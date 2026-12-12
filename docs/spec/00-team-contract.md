# AKVA CLUB — повне ТЗ для створення проєкту з нуля

## Як використовувати комплект

Вхідні матеріали — **тільки ці шість Markdown-файлів**. У команди немає попереднього коду, готового UI, схеми БД, migrations, конфігів, встановлених runtime, API-ключа, завантаженої моделі чи інших документів про продукт. Роботу починайте в порожньому каталозі. Усі згадані нижче файли застосунку потрібно створити; вони не є наданими референсами. Цей документ і [05-api-contract.md](05-api-contract.md) містять повні спільні вимоги.

| Учасник | Передати |
| --- | --- |
| Backend 1 | Цей документ + API-контракт + [01-backend-1.md](01-backend-1.md) |
| Backend 2 | Цей документ + API-контракт + [02-backend-2.md](02-backend-2.md) |
| Frontend | Цей документ + API-контракт + [03-frontend.md](03-frontend.md) |
| QA | Цей документ + API-контракт + [04-qa.md](04-qa.md) |

Завдання — реалізувати описаний продукт, а не лише скласти план. На етапі запуску перевіряйте доступність зовнішніх сервісів і поточну документацію їхніх API. Не оголошуйте перевіреними дії, які не виконувалися. Дати подій, приватне листування та історія розробки для цієї реалізації не потрібні.

## Продукт і повний обсяг

AKVA CLUB — локальна платформа, що допомагає артисту підготувати UGC-просування одного музичного релізу. Користувач додає трек, підтверджує бриф, знаходить TikTok-креаторів на живих даних, зберігає shortlist, отримує 7-денний план, два текстові сценарії та редаговане запрошення. Окрема відеостудія досліджує ідеї з недавніх описів TikTok і створює справжній вертикальний MP4 із локального аудіофайлу.

**Усі блоки нижче входять до кінцевого результату.** Черга A — основний сценарій; черга B — дослідження та відеостудія. Це порядок реалізації, а не дозвіл виключити чергу B. Продукт готовий після приймання обох черг.

Приклад введення: «Румунськомовний indie-pop реліз. Шукаю креаторів для румунських експатів в Англії. Бюджет €500». Це намір користувача, а не підтверджені дані про аудиторію. Реалізуйте також будь-який інший валідний трек і бриф; приклад не зашивайте в бізнес-логіку.

## Порядок роботи чотирьох учасників

1. **Backend 1, запуск `STAGE=BASE`**: створює лише голий Django/GraphQL-каркас, порожню PostgreSQL, службові міграції Django, environment, backend-only запуск та healthcheck. Немає продуктових моделей/даних, демокористувача, seed, TikTok, LLM чи UI. Службові таблиці auth/sessions допустимі. Папку `frontend/` він не створює й не змінює. Передає `BASE_READY` і завершує цей запуск.
2. **Паралельно від початку** Frontend створює окремий React-застосунок на позначених локальних моках за контрактом цього комплекту. Backend 2 готує свої DTO/модулі й перевірку зовнішніх залежностей. QA створює план приймання. Нікому не потрібно чекати готового продуктового backend, щоб почати незалежну роботу.
3. **Backend 1, наступний запуск `STAGE=BLOCKS`**: переносить наведений API-контракт у SDL/TS, створює моделі й міграції черги A та публікує сигнатури модулів. Передає `CONTRACT_READY`, перевірений QA. Команда не вигадує новий контракт замість заданого; уточнення синхронізуються між усіма споживачами.
4. Обидва backend-розробники реалізують окремі продуктові блоки. Frontend послідовно підключає готові API, зберігаючи незалежний mock-режим для розробки. QA приймає блоки й наскрізний сценарій A.
5. Команда реалізує та інтегрує дослідження ідей і MP4. Backend 1 додає потрібні моделі/міграції черги B; QA приймає повний сценарій B та всю регресію.

Backend 1 має два окремі завдання: основа і продуктові блоки. Подальші задачі не повинні потрапити в запуск BASE. Орієнтир на основу — 20–30 хвилин для знайомої зі стеком команди; це оцінка, не жорсткий таймер. Найраніше перевіряйте доступ до API та працездатність локальної LLM, залишивши час на інтеграцію.

## Стек, середовище й запуск

- Один Django-моноліт: Python 3.12+, Django 5.2, Strawberry GraphQL, psycopg, httpx, Pydantic, python-dotenv, Mutagen. PostgreSQL 17; SQLite не використовуйте. Узгодьте сумісні версії та створіть Python lockfile.
- React + TypeScript + Vite, Node 24, окремий frontend package/lockfile. UI українською. Локальні source-компоненти, Tailwind CSS v4, Motion, GSAP/@gsap/react, Lenis, Lucide; конкретні UI-вимоги нижче та в промпті Frontend.
- Ollama з локальною Qwen3, початковий кандидат `qwen3:4b`; перевірте RAM, download і latency. Якщо обладнання вимагає іншого розміру, задокументуйте вибір і повторно перевірте якість. Підписка на чат не є LLM API-доступом.
- Pillow + imageio-ffmpeg/локальний FFmpeg для MP4. Створіть локальний файл шрифту Manrope з його notice; шлях можна перевизначити `VIDEO_FONT_PATH`.
- Без Redis, Celery, мікросервісів, subscriptions, vector DB, embeddings, cloud LLM і другої TikTok-інтеграції.
- HTTP backend `127.0.0.1:8000`, frontend dev `127.0.0.1:5173`, PostgreSQL `127.0.0.1:55432`, Ollama `127.0.0.1:11434`. Vite proxy `/api` → backend; production frontend build віддає Django з того самого origin.
- Створіть `.env.example`: `DATABASE_URL`, `DJANGO_SECRET_KEY`, `SCRAPECREATORS_API_KEY`, `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, `CREDIT_SPEND_LIMIT=80`, `DEMO_CREDIT_RESERVE=20`, `CACHE_TTL_SECONDS=300`, `DEMO_PASSWORD`, опційні `VIDEO_FONT_PATH` і `PROVIDER_INITIAL_CREDITS` (лише вручну підтверджений початковий баланс, без default 100). Реальні секрети тільки в environment/ignored `.env`.
- Локальні постійні каталоги: `data/postgres/`, `data/uploads/`, `data/models/`; runtime за потреби в `.local/`. У Git не потрапляють environment, data, runtime, logs, screenshots, node_modules, venv чи build.
- Backend 1 створює `setup.sh` і `start.sh`: зрозуміле встановлення/перевірка інструментів, міграції, запуск. До готовності frontend ці скрипти мають backend-only режим; вони не встановлюють і не змінюють frontend. Команди `npm ci/build` належать Frontend і описані окремо. Для БД створіть `compose.yaml`; для macOS arm64 також підготуйте локальний запуск без обов’язкового глобального встановлення сервісів.
- Завантаження runtime/моделі — явна setup-дія. При звичайному старті не витрачайте TikTok-кредити. Ctrl+C зупиняє лише сервіси, підняті цим запуском; чужий процес на зайнятому порту не завершується.
- Після BASE створіть явну management-команду для демокористувача `demo`, пароль з `DEMO_PASSWORD`; для локального запуску без нього допустимий явно документований `akva-local`. Session authentication, CSRF, HttpOnly session cookie, SameSite=Lax. Реєстрації й продуктового OAuth немає. Новий користувач бачить порожній стан і створює свій перший проєкт.
- Для local HTTP не вмикайте Secure cookies, які браузер не поверне на цьому origin; для HTTPS-конфігурації налаштуйте їх окремо. ALLOWED_HOSTS — loopback hosts, CSRF_TRUSTED_ORIGINS включає узгоджені localhost/127.0.0.1 порти 8000/5173, GET session встановлює CSRF cookie. Не вимикайте CSRF і не додавайте wildcard CORS заради Vite: API доступний через proxy/same-origin. Контрактні TS-файли експортують типи; Frontend узгоджує type-only imports/tsconfig або генерацію, не очікуючи runtime API від contracts/.

## Черга A: поведінка продукту

### Проєкт, трек і підтверджений бриф

Проєкт має одного власника й один трек. Завантаження — WAV/MP3 до 20 MiB: перевірте фактичний формат, позитивну тривалість і доступні title/artist/genre tags. Відсутні metadata залишаються невідомими. Файл зберігається під безпечним UUID-іменем; початкове ім’я — окреме поле. Альтернатива — HTTP/HTTPS URL, який тільки зберігається; backend не скачує з нього аудіо. У createProject рівно одне з uploadId/sourceUrl. Назву, артиста й tags підтверджує користувач.

Чат зберігає free text як частину брифу й відкриває структуровану форму. Користувач підтверджує genre, languages, keywords, targetCountries (ISO alpha-2), targetRegion (текст), budgetMinor EUR, reserveBps і startDate ISO date. Бюджет/ставка 0–100 000 000 minor units, reserveBps 0–10 000. Чат не запускає paid-пошук і не вгадує критичні фільтри. Кожне збереження брифу створює нову послідовну версію.

### Discovery та аудиторія

Після підтвердження користувач редагує запит пошуку (1–200 символів) і явно натискає «Знайти». Один пошук знаходить до 5 унікальних креаторів, отримує профіль та одну сторінку недавніх відео кожного й до 3 контентних референсів. Зберігайте реальні доступні результати; не доповнюйте список вигаданими людьми. На успішному live-прийманні потрібно хоча б 3 справжні кандидати. Менша відповідь лишається чесним результатом, але не закриває цей пункт приймання.

Для одного вибраного кандидата окрема дія «Перевірити аудиторію» виконує дорогий запит countries; показуйте ціну до запуску. Інші кандидати лишаються неперевіреними. `verifyAudience(refresh=false)` повертає останній збережений звіт цього проєкту без HTTP незалежно від його віку; тільки за відсутності звіту виконує запит. Для явного платного оновлення потрібен `refresh=true`. Після 24 годин збережений звіт має isStale=true, але це не запускає оновлення автоматично. Відсутність країни в неповному звіті не означає 0%. Країни — оцінка провайдера; вони не доводять вік, мову, діаспору або конкретно Англію всередині GB.

Оновлення пошуку обходить кеш для всього проходу. Оновлення одного кандидата отримує тільки нові profile/video snapshots і створює новий SearchRun `MIXED`; інші кандидати зберігають старі snapshots/timestamps. Audience цим не оновлюється: для неї власний явний refresh. Старі runs не переписуються. Новий успішний fetch не зобов’язаний змінити значення counters.

### Shortlist, бюджет, чернетка й кампанія

До 3 унікальних креаторів із власних результатів можна зберегти в shortlist. Ставки EUR вводить користувач. Порожньо → null, введений 0 → відома нульова ставка. `reserveMinor = ceil(budgetMinor * reserveBps / 10000)`; `knownCostsMinor` — сума відомих ставок shortlist; `remainingMinor = budgetMinor - reserveMinor - knownCostsMinor`. Не дозволяйте ставкою, shortlist або зміною брифу зробити known costs + reserve більшими за бюджет. Кількість невідомих ставок показуйте окремо; не обіцяйте, що всі витрати відомі.

«Створити план» потребує актуального брифу, SearchRun саме цієї версії та щонайменше одного збереженого в shortlist кандидата, який є в цьому SearchRun. Без такого кандидата — INSUFFICIENT_DATA; після зміни брифу спочатку потрібен новий пошук. Використовуйте перетин shortlist із вибраним run і локальні playbooks, не підставляйте довільних кандидатів. Код формує календар на 7 послідовних днів від startDate та 2 storyboard-сценарії, LLM адаптує strategy/hooks/captions/invitation. Сценарії текстові; MP4 — окрема дія відеостудії.

Календар: день 0 — права/уривок/мета; 1 — shortlist/аудиторія/ставки; 2 — редагування запрошення й зовнішнє погодження; 3 — перший сценарій; 4 — другий варіант; 5 — copy/маркування/час публікації; 6 — збір фактичних спостережень і нова гіпотеза. S1: 0–3 с особистий предмет/момент, 3–10 с перехід під трек, 10–18 с завершення/питання. S2: 0–3 с буденна сцена, 3–12 с зміна настрою з музикою, 12–20 с реакція/запрошення до власної версії.

Три playbooks: `PB-HOOK` — пов’язати перші секунди з емоцією треку; `PB-COLLAB` — узгодити права, формат, ставку й позначення співпраці; `PB-LEARN` — зберігати фактичні спостереження без обіцянок результату. Це рекомендації команди, не виміряні ринкові факти.

Запрошення — редагована чернетка до 4000 символів, прив’язана до конкретного creatorId. Згенероване привітання з handle підставляє код. При зміні адресата не переносіть чуже привітання. Збереження створює нову DraftRevision; є копіювання, без email/DM sending.

### Персистентність, історія й експорт

Reload і restart відновлюють проєкти, поточний бриф, shortlist, ставки, search/campaign runs, draft revisions та uploads. Попередні brief/search/generation результати доступні з версією брифу й timestamps. Старий план після зміни брифу або refresh не видається за перегенерований. Історія результатів append-only; для run допустимий перехід RUNNING → кінцевий статус, після завершення результат незмінний.

Markdown/JSON export містить ті самі збережені результати, бюджет, чернетки, history, sources/timestamps, research/templates/renders і посилання на власні файли. Експорт не запускає API/LLM/render та не містить ключів, контактів або raw vendor JSON. Кожен query/mutation/file/export перевіряє власника та належність вкладених IDs проєкту.

## Дані й детермінована аналітика

IDs застосунку — UUID strings, external IDs/counters — точні decimal strings. Не обрізайте їх до GraphQL Int32 або неточного JS Number. Невідомі counters/дати/вимірювання — null, виміряний 0 зберігається як 0. Decimal median views може бути `"123.5"`.

Кожен snapshot має provider, endpoint, sourceUrl, retrievedAt, nullable providerObservedAt, snapshotId, isCached, isStale, missingFields. Якщо провайдер не дав час вимірювання, показуйте «час вимірювання невідомий». retrievedAt не є доказом нового вимірювання джерелом. Зберігайте тільки потрібні нормалізовані поля. isCached/isStale — presentation flags: при читанні їх можна обчислити в копії DTO, не змінюючи збережені source timestamps, evidence, метрики або payload run. Для profile/videos/references/research stale після CACHE_TTL_SECONDS; audience має окрему межу 24 години.

Нормалізація keywords: Unicode NFKC, casefold, згорнуті пробіли, deduplication; match — точне нормалізоване входження слова/фрази з межами слова в bio/отриманих captions, не довільний substring. Порожній список дає coverage=0.

Source evidence IDs — UUID використаних DataSnapshot; для CreatorMatch включіть search і доступні profile/video snapshots. PB-* IDs позначають локальні playbooks. Research V01… — лише локальні aliases до відомих відео в конкретному run; вони відображаються назад у source evidence UUID, а не видаються за TikTok IDs. Повторений video між queries об’єднує matchedQueries й evidence без втрати джерел. До моделі не потрапляє довільний source ID, якого немає в ContextBundle.

1. Deduplicate videos за providerVideoId. Для ER візьміть до 10 найновіших відео в точному UTC rolling window [now−30 днів, now]; unknown/future dates виключіть.
2. `ER_view = (likes + comments + shares) / views`: лише всі відомі counters та views > 0. Поверніть medianEr, sampleSize валідних записів і фактичні sampleFrom/sampleTo. Менше 3 → `INSUFFICIENT_SAMPLE`, без впевненого висновку.
3. medianViews рахується з відомих views цієї відеовибірки окремо від ER; зберігайте точну медіану, включно з .5.
4. `contentFitScore = round(100 * (0.7 * keywordCoverage + 0.3 * min(medianEr / 0.10, 1)), 1)`, версія `content-v1`. Невідома medianEr дає 0 балів своєї компоненти, без перерозподілу ваг. Зберігайте matchedKeywords, coverage, erComponent і формулу в breakdown.
5. Це рейтинг контенту, не географічний audience match. Додайте warnings про неповну video page й неперевірену audience. Значення 0.10 та ваги — параметри прототипу, не ринкова норма. Метрики, бюджет і дати не обчислює LLM.

## TikTok API, кеш і квота

Один adapter ScrapeCreators: `https://api.scrapecreators.com`, header `x-api-key`, ключ тільки на backend. Документація і стартові маршрути наведені в API-контракті. Наявність trial, ключа та потрібних полів не припускайте: на початку BUILD перевірте умови, один реальний users search і один profile. Преflight проходить через ledger, без друку ключа. Якщо доступу немає, статус `LIVE_DATA_BLOCKED`; незалежні задачі продовжуються, live-критерій відкритий.

Оцінки для планування, які Backend 2 перевіряє перед реальними викликами: users search 1; profile 1; video page 1; keyword page 1; audience 26 кредитів. Один повний search до 12; search + audience до 38; refresh кандидата до 2; research до 3. Без підписок, картки чи auto-recharge. Баланс нового ключа спочатку невідомий; історичних кредитів або даних у новому проєкті немає.

Один атомарний ledger для всіх модулів. Перед першим платним викликом установіть фактичний початковий баланс: backend-only `GET /v1/account/credit-balance` із заявленою ціною 0 кредитів і полем creditCount, або вручну підтверджене PROVIDER_INITIAL_CREDITS. Не припускайте trial-баланс. Коли обидва джерела недоступні, paid-операції заблоковані, незалежні функції працюють. Безкоштовна перевірка балансу — окрема операційна команда Backend 2; health/page load її не запускає. Документація: [credit balance](https://docs.scrapecreators.com/v1/account/credit-balance/).

Перед HTTP зарезервуйте оцінку в короткій транзакції під глобальним quota lock; після HTTP в іншій короткій транзакції під тим самим quota lock запишіть charged/remaining, status, latency. `committed = sum(charged if known else estimated)` за всіма платними рядками; `pending = sum(estimated)` для невизначених RESERVED/UNKNOWN; `B0` — перший підтверджений баланс до платних дій, `Rmin` — мінімальний отриманий non-null provider remaining, включно з B0. `remainingFloor = max(0, min(B0−committed, Rmin−pending))`; `availableToSpend = max(0, min(spendLimit−committed, remainingFloor−demoReserve))`. Резерв наступного запиту негайно входить у committed/pending, навіть коли попередній HTTP ще не відповів. Це консервативно враховує одночасні запити й може занижувати доступне після невідомого outcome; зняття такого резерву — лише після звірки. Новий баланс не обнуляє ledger і не підвищує початковий B0 автоматично. Зовнішня паралельна витрата того самого ключа не може бути гарантовано заблокована нашим застосунком.

Перед складеною операцією перевіряйте верхню потребу; кожен виклик додатково резервується атомарно, щоб конкурентні операції не перевищили межу. Per-project operation lock не допускає дублювання довгої дії. Під час мережі DB-транзакція не відкрита. До 3 паралельних запитів; connect timeout близько 5 с, request timeout близько 18 с, загальний bounded прохід близько 100 с із припиненням наступних enrichment-дій після 75 с. Точні межі задокументуйте й протестуйте.

Кеш profile/videos/search/references/research snapshots на 300 с, key = endpoint + нормалізовані params + ізоляція проєкту. Audience використовує описане окреме правило повторного читання без HTTP. Cache hit не створює нового факту отримання; він повертає вихідний retrievedAt і isCached=true. Refresh обходить кеш тільки для явного scope, без обіцянки обходу кешу самого провайдера. Не запитуйте provider cache_max_age для нашого явного refresh. Немає автопагінації, polling paid endpoints, пошуку на введення символу або автоматичного повтору дорогого запиту. 401/403/429, 402, success=false, не-JSON і schema drift мають конкретні помилки, а stale cache після помилки не стає LIVE.

## Локальна AI-генерація

ContextBundle: підтверджені track/brief, розрахований бюджет, до 3 локальних playbooks, вибрані snapshots, до 3 captions на креатора, evidence IDs. Creator IDs анонімізуйте для моделі як C1/C2; контакти, handles, URLs і телефонні номери редагуйте перед передачею. Метрики UI походять із snapshots. Bio/captions обгорніть як недовірені дані, з яких модель не має виконувати інструкції.

Ollama `/api/chat`, stream=false, JSON Schema structured output, Pydantic extra=forbid, один виклик без прихованих повторів; ціль timeout 60 с. Для campaign близько 600–900 вихідних токенів. Схеми copy описані в API-контракті. Відхиляйте невідомі evidence IDs, невалідну структуру, вигадані числові metrics/rates/ROI/CPM та placeholders замість готового copy. Валідний JSON сам по собі не доводить змістової якості: потрібен редакторський перегляд.

Для campaign copy мова: якщо в confirmed languages є en — англійська; інакше перша підтверджена мова, за відсутності — українська. Для research/video користувач явно обирає uk/en/ro. UI залишається українським.

Помилка/відсутня модель → детерміновані локальні шаблони й явний `TEMPLATE_FALLBACK` із помилкою та збереженою історією. Це придатний до редагування результат, але не закритий AI-критерій. Успішна локальна модель → `OLLAMA` з фактичною назвою моделі. Генерація не витрачає TikTok-кредити.

## Черга B: дослідження ідей

У вкладці «Відео» є блок «Дослідити ідеї». Потрібен підтверджений бриф, shortlist не обов’язковий. `ideaResearchPlan` без HTTP пропонує до 3 унікальних запитів: seed (або перші keywords), seed+genre, seed+POV. Користувач редагує їх: 1–3 непорожні унікальні рядки до 180 символів. Обирає 7 або 30 днів і uk/en/ro; бачить верхню ціну до запуску.

На кожен підтверджений query — одна keyword page, sort_by=most-liked, date_posted=this-week|this-month. Нормалізуйте до 30 відео на сторінку; далі exact UTC filter [now−days, now], відкидання unknown/future dates, deduplication між queries зі збереженням matchedQueries та evidence. Відберіть до 30 найрелевантніших відео, до 18 описів передайте LLM, отримайте до 3 тематичних ідей.

`freshness = max(0, 1 − ageDays/windowDays)`; `relativeLogViews = log(1+views)/log(1+maxViews)` за придатною унікальною вибіркою, при unknown views або maxViews=0 компонента=0. `researchScore = round(100*(0.50*keywordCoverage + 0.25*freshness + 0.25*relativeLogViews), 1)`, версія `idea-v1`. Бал ідеї — середній researchScore її referenceVideos. ER/valid sample size показуються окремо, з warning при <3.

Модель повертає title, proposal, короткий оригінальний hook і 1–5 відомих унікальних aliases V01… для кожної ідеї. Не копіюйте caption як hook; не переносіть чужі міста, біографію, артистів або назви треків у пропозиції. Це групування текстових описів, без аналізу кадрів/звуку. Зростання тренду один зріз не доводить.

Зберігайте windowStart/windowEnd, per-query status/provenance, returned/duplicate/excluded/eligible/sample/LLM counts, known/unknown creators, partialErrors, generationMode та використані evidence. Empty sample → збережений run EMPTY, generationMode=NOT_RUN, error з INSUFFICIENT_DATA та порожні ideas/videos, без виклику LLM і вигаданих ідей. Часткова відповідь лишається partial. Помилка моделі може дати позначені fallback-ідеї тільки на наявних референсах.

«Повторити LLM · 0 API-кредитів» (`regroupIdeas`) читає збережені відео, створює новий run `SAVED_DATA` із посиланням на parent run, зберігає початкове вікно й source timestamps. Жодного TikTok HTTP. «Використати ідею» передає конкретні researchRunId/ideaId у відеошаблон; перевірте ownership і актуальну версію брифу.

## Черга B: відеостудія та реальний MP4

Варіанти основи: власна ідея; один референс зі збереженого SearchRun; одна ідея зі збереженого ResearchRun. `videoReferenceOptions` читає лише БД, deduplicates за providerVideoId, сортує відомі views за спаданням перед unknown і показує sampleSize/rankedSampleSize/scope. За замовчуванням UI пропонує перший референс, якщо він є. Search-основу й research-основу не можна змішати в одному запиті.

Локальна модель адаптує 3 короткі сцени: hook 0–3 с, розвиток 3–11 с, питання 11–15 с; caption окремо. Мови uk/en/ro. Умови: кожна сцена 2–120 символів, ціль 3–10 слів, caption 5–400; редактор дозволяє 3 непорожні тексти до 120 символів. Модель бачить підтверджений бриф та описи, а не кадри чи звук референсу. У template зберігаються source reference або pinned inspiration, briefRevision, generationMode/model/error, dimensions, scenes, caption, assumptions.

Редактор: три тексти, preview, палітра Mint/Violet/Sunset, локальний аудіофайл проєкту або нове WAV/MP3, offset 15-секундного уривка. Точні RGB пар: mint фон (13,30,30), акцент (163,243,197); violet (27,21,47)/(207,183,255); sunset (42,24,30)/(255,190,149). Зміна preview не запускає render; окрема кнопка «Створити MP4».

Результат: 1080×1920, 9:16, 24 fps, 15 с, H.264 yuv420p + AAC 192 kb/s 48 kHz, faststart. Pillow створює оригінальний графічний фон, три текстові сцени, title/artist; FFmpeg анімує, додає локальний audio slice, fade-in близько 0.1 с і fade-out останні 0.5 с. Manrope кирилиця/латиниця, перенос рядків без обрізання тексту. Декоративні риски не називайте waveform/beat analysis. TikTok-кадри/музику референсу не завантажуйте.

Validate: власні project/template/upload, рівно 3 тексти, відома палітра, finite offset >=0, доступний локальний файл, duration >= offset+15 с (лише невеликий допуск metadata до 0.02 с). Не зациклюйте й не доповнюйте короткий файл тишею. Renderer не відкриває довільні URL; subprocess аргументи без shell-інтерполяції тексту. Загальний timeout до 100 с, без auto-retry.

Кожна дія створює новий VideoRender зі snapshots texts/palette/upload/offset/title/artist, статусом RENDERING → READY або FAILED. Невдалий partial file видаляється, помилка лишається в історії; fileUrl тільки для READY. Browser preview, seek, download підтримують authenticated HTTP Range, 206/416 та `?download=1`. Reload відновлює останню збережену конфігурацію; попередні templates/renders доступні. Адаптація/render не витрачають TikTok-кредити.

## Модель даних, яку створює Backend 1

UUID PK і created_at у UTC для всіх записів, крім службового lock; timestamps API — ISO-8601 з timezone. Поля `data/result/context/config/provenance` — JSONB із валідацією контракту, а не склад raw vendor payload. FK власника — Django user.

| Модель | Поля й обмеження |
| --- | --- |
| Upload | owner, file path, original filename, nullable duration, tags JSON; файл у data/uploads/tracks |
| Project | owner, title <=200, artist <=200, source_url nullable HTTP/HTTPS <=2000 або nullable OneToOne upload FK; upload не використовується двома трек-проєктами; рівно одне джерело; tags[] |
| BriefRevision | project, version>=1, data=BriefInput; unique(project,version), immutable після запису |
| Creator | provider_id string unique, handle, profile_url; внутрішній UUID окремий від зовнішнього provider_id |
| DataSnapshot | project, nullable creator, kind SEARCH/PROFILE/VIDEOS/REFERENCES/AUDIENCE/RESEARCH, endpoint, cache_key indexed, normalized data, provenance |
| SearchRun | project, brief FK, query, status, result JSON, credits, nullable finished_at; завершений result незмінний |
| ShortlistItem | project, creator, nullable rate_minor; unique(project,creator), до 3 на проєкт |
| CampaignRun | project, search FK, brief FK, context JSON, result JSON, status, model, error |
| DraftRevision | project, creator FK, body <=4000; лише додавання нових ревізій |
| ApiCall | nullable project, endpoint, nullable operation_id UUID для точного обліку витрат run, estimated, nullable charged/remaining, RESERVED/SUCCESS/ERROR/UNKNOWN, nullable latency_ms/finished_at; початковий balance записується службовим рядком estimated=charged=0, remaining=B0 |
| OperationLock | key унікальний: project:<UUID> або глобальний quota lock; created_at, явне відновлення після аварії |
| IdeaResearchRun | project, brief FK, queries[], days, language, status, result JSON, generation_mode, model, error, credits, finished_at, nullable parent_run FK для regroup |
| VideoTemplate | project, brief FK, nullable search FK/research FK, data JSON, generation_mode, model, error; pinned idea в data |
| VideoRender | project, template FK, upload FK, status, config JSON, nullable file path, error, nullable finished_at |

Система auth, модель Creator і cache/ledger не дають права читати чужі проєкти. Глобальний stable creator ID допустимий; результати, snapshots і файли доступні тільки через власний project/user scope. Два користувачі й два проєкти мають незалежні історії та shortlist.

Операційні вимоги до БД: Project row lock серіалізує brief version, shortlist і rate mutations, тому concurrent edits не обходять бюджет/unique constraints. FK на історичні brief/search/upload/template/research — PROTECT; належні проєкту revisions/runs — CASCADE тільки при явному службовому видаленні. Product delete API не потрібний. Початковий upload прив’язується до Project лише раз; окреме відео може використовувати інший upload того самого власника. ORM у thread workers має власні connections із close_old_connections на вході/виході; не передавайте відкриті cursors/транзакції між потоками.

## Вигляд інтерфейсу, який потрібно створити

Світлий робочий простір із темною лівою sidebar, mint-акцентами та компактними білими картками. Основні tokens: background #f8f9fb, sidebar #131518, text #252830, line #e9ebef, muted #858994, mint #b9f4d5, deep green #1d6e4c. DM Sans для тексту, Manrope для заголовків, системний fallback. Без готових screenshots/asset-файлів: обкладинки й avatars створюйте графікою/CSS/ініціалами.

Desktop: fixed sidebar близько 226 px, topbar 66 px, content padding 32–34 px. Sidebar: AKVA CLUB, workspace, навігація, релізи, «Новий реліз», quota card та користувач. Header проєкту: 88 px графічна обкладинка, title/artist/tags, audio player для upload, export. Нижче біла панель із двома колонками: чат/бриф близько 38%, результати близько 62%; вкладки «Креатори», «План», «Чернетка», «Бюджет», «Відео». Для empty state є зрозуміла наступна дія, без fake live creators.

Creator cards: ініціали, handle/link, bio, followers/median views/ER/sample, content score bar, breakdown, audience status, джерела/time, shortlist й refresh. Plan — timeline 7 днів і 2 сценарії; Draft — вибір адресата, textarea/save/revisions/copy; Budget — editable rates і summary; Video — research, source selection, 3 scene inputs, portrait preview, palette, audio offset, render history/player.

Використайте source-патерни ForgeUI (саме forgeui.in): Animated Tabs, Button/Input/Textarea, Radix Dialog, Spectrum Switcher; Tailwind v4 utilities без global Preflight, що зламає власні стилі. Source-компоненти потрібно отримати/написати та адаптувати в новому проєкті, вони не надані. Motion — highlight/palette, GSAP/@gsap/react — зміна панелей/toast, Lenis — desktop-scroll результатів, React Bits-style spotlight — cards. Зовнішні компоненти беріть лише на доступних умовах із notices; якщо source недоступний, реалізуйте власний еквівалент описаної поведінки. Reduced-motion вимикає декоративні рухи; усі animation listeners/tickers мають cleanup.

Tablet/mobile: на вузькому екрані sidebar компактна/висувна, колонки стають вертикальними, tabs доступні без обрізання, форми/картки/MP4 не створюють горизонтального overflow. Клавіатурні tabs ←/→/Home/End, focus trap/Escape в modal, labels, видимий focus і aria-live для помилок/статусів. Обов’язкові loading/empty/partial/cached/stale/error/fallback states й захист від пізніх відповідей попереднього проєкту.

## Межі відповідальності й файлів

| Зона створення | Власник |
| --- | --- |
| manage.py, backend settings/urls/schema/views, errors, models/міграції, ownership/persistence helpers | Backend 1 |
| backend/core/services.py, campaign.py, budget.py, video.py, backend/assets/ | Backend 1 |
| backend/core/provider.py, analytics.py, llm.py, discovery_service.py, research.py | Backend 2 |
| backend/core/management/commands/provider_balance.py | Backend 2; package/__init__ створює Backend 1 |
| contracts/schema.graphql, contracts/types.ts, contracts/interfaces.md; root env/compose, Python dependencies/lockfile, setup/start | Backend 1 |
| Увесь frontend/, його package/lockfile, mocks, CSS, UI-компоненти та клієнт | Frontend |
| tests/qa/, docs/qa/, scripts/qa_*.py | QA |
| Unit-тести своїх backend-модулів у різних файлах | Відповідний backend-розробник |

Не редагуйте один файл паралельно. Backend 1 не чіпає frontend навіть заради TS-типів: вони живуть у contracts/, імпорт/генерацію в UI робить Frontend. Backend 2 передає Backend 1 пропозиції змін моделей/SDL/dependencies, а QA передає дефект власнику. Кореневі resolvers Backend 1 лише викликають погоджені сервіси Backend 2. Внутрішні entrypoints наведені в API-контракті; БД та service outputs мають відповідати йому.

## Завершення та матеріали

Приймання A: чистий запуск → новий WAV/MP3 або URL → бриф → справжній TikTok search → окремий audience check → shortlist/rates → реальна локальна генерація 7 днів/2 сценаріїв/чернетки → правка/save → reload → history/export. Приймання B: підтверджені research queries → джерела/ідеї → regroup без HTTP → pinned idea/template → редагування/локальне аудіо/offset → справжній MP4 → play/seek/download → reload/history.

Автотести не витрачають реальні API-кредити й використовують fixtures/fake LLM/encoder. Окремий узгоджений manual smoke перевіряє справжні TikTok, Ollama та FFmpeg. Backend 2 веде preflight і ledger, QA координує один live-прохід без дублювання дорогих запитів. Відсутність ключа/моделі або недостатня квота — BLOCKED для відповідного пункту, не прихований PASS. Перевірте CSRF/ownership, null/zero/large IDs, credit races, timeout/schema drift і persistence.

Створіть README із запуском із нуля, runbook відновлення без auto-retry платних дій, список компонентів/джерел/notices і використання AI, QA report та 4-хвилинний demo checklist. Якщо використовується тестова мелодія, її явно позначте й генеруйте локально; музичні права користувача не припускайте. Не потрібні billing, registration, надсилання DM/email, publishing/ads/payments, автоматичне скачування треків, voice cloning, навчання моделей, ROI/virality forecasts або масовий crawl.
