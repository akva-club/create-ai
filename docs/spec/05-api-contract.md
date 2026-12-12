# AKVA CLUB — контракт, який потрібно реалізувати з нуля

Це частина комплекту промптів. Жодного готового API або файла схеми на старті немає. Backend 1 створює `contracts/schema.graphql` за SDL нижче, `contracts/types.ts` за його типами й JSON-формами та `contracts/interfaces.md` за внутрішніми стиками. Frontend створює client/mocks за цим самим документом. На STAGE=BASE потрібен лише health; інші поля додаються на STAGE=BLOCKS.

## Правила серіалізації та помилок

- UUID застосунку передаються рядками; `CreatorMatch.creatorId`, audience/shortlist/draft creatorId — внутрішній UUID Creator. `CreatorSnapshot.providerId` — зовнішній ID TikTok. `VideoSnapshot.creatorId` — nullable зовнішній ID автора, він не є UUID для mutations. Невідомий автор не збільшує knownCreatorCount.
- Лічильники — nullable невід’ємні decimal strings, наприклад `"9007199254740993"`; medianViews додатково може мати `.5`. Усередині Python рахуйте exact integers/Decimal. Частки/ER/score — Float. Гроші — Int minor units EUR із лімітом 100 000 000, reserveBps — Int 0–10 000. Це не лічильники TikTok.
- Datetime — ISO-8601 з timezone, date — YYYY-MM-DD. Відсутні значення — null; списки без записів — [], без прихованих fake records. `error`/`generationError` без помилки — порожній рядок.
- `VideoRender.filename` — початкове ім’я використаного audio upload для відновлення редактора; filename MP4 download задається окремо через Content-Disposition як akva-video-<renderId>.mp4. Не перейменовуйте audio metadata на вигаданий відеофайл.
- GraphQL domain error: `errors:[{message,extensions:{code}}]`; клієнт перевіряє errors навіть при HTTP 200. HTTP endpoints: `{code,message}` з відповідним 4xx/5xx. Session auth, CSRF, Content-Type application/json; multipart лише uploads.
- Codes: AUTH_REQUIRED, CSRF_FAILED, VALIDATION_ERROR, PROVIDER_NOT_CONFIGURED, QUOTA_EXCEEDED, RATE_LIMITED, UPSTREAM_TIMEOUT, UPSTREAM_UNAVAILABLE, SCHEMA_CHANGED, INSUFFICIENT_DATA, LLM_UNAVAILABLE, OPERATION_IN_PROGRESS, RENDER_FAILED. NOT_IMPLEMENTED допустимий лише під час розробки, не в прийнятому блоці.
- Search/research run status: RUNNING, LIVE (усі нові успішні API), CACHED (лише cache), EMPTY (успішно отримана порожня придатна вибірка), PARTIAL (частина джерел недоступна), MIXED (новий refresh одного кандидата або змішані джерела), FAILED; research regroup додатково SAVED_DATA. Кінцевий збережений result незмінний; isCached/isStale можуть обчислюватися як presentation flags у копії DTO.
- Generation mode: NOT_RUN до генерації або при відсутній придатній вибірці; OLLAMA для успішної моделі; TEMPLATE_FALLBACK для шаблону. Campaign status: RUNNING, OLLAMA, TEMPLATE_FALLBACK, FAILED; FAILED може мати result=null. Video render: RENDERING, READY, FAILED. `audienceVerification` у match — UNKNOWN або PROVIDER_ESTIMATE; audience має verification=PROVIDER_ESTIMATE, completeness=PARTIAL, coverage=UNKNOWN, якщо джерело не підтвердило більше.

## HTTP

| Метод/маршрут | Контракт |
| --- | --- |
| GET /api/health/ | 200 `{status:"OK",database:"CONNECTED"}` або 503 `{status:"ERROR",database:"UNAVAILABLE"}`. Після входу додайте integration/ledger fields нижче. Не запускає TikTok-пошук, генерацію або render |
| GET /api/session/ | Встановлює csrftoken cookie; `{authenticated:boolean,username:string|null}` |
| POST /api/session/ | Body `{password:string}` для demo; CSRF header X-CSRFToken; повертає session state; неправильний пароль → AUTH_REQUIRED |
| DELETE /api/session/ | CSRF, logout, session state authenticated=false |
| POST /api/uploads/ | Auth+CSRF, multipart `file`; `{uploadId,filename,duration:number|null,tags:{title?:string,artist?:string,genre?:string}}` |
| GET /api/uploads/{uploadId}/audio/ | Auth власника, локальний файл з коректним content type; без довільного filesystem path у запиті |
| POST /api/graphql/ | Auth для всього продуктового API, JSON `{query,variables}`; health може працювати без session |
| GET /api/projects/{id}/export?format=md|json | Auth власника, attachment із збереженим проєктом/history/sources; невідомий format → VALIDATION_ERROR |
| GET /api/video-renders/{id}/file/ | Auth власника, READY MP4; `?download=1` — attachment; bytes Range → 206+Content-Range/Accept-Ranges, некоректний range → 416 |
| HEAD /api/video-renders/{id}/file/ | Та сама auth/Range/status/headers, що GET, але без response body; full Content-Length або довжина requested range |
| GET / та /assets/... | Production build React; не дозволяє path traversal |

Authenticated health додатково повертає `provider:"ScrapeCreators"`, `liveData:"CONFIGURED"|"LIVE_DATA_BLOCKED"`, `liveSearchVerified:boolean`, `audienceVerified:boolean`, `llm:"READY"|"MODEL_MISSING"|"UNAVAILABLE"`, `model:string`, `llmGenerationVerified:boolean`, `quota:QuotaStatus`. Ознаки verified обчислюються з фактичних власних збережених успішних runs/snapshots, не з наявності ключа; llm readiness не є успішною генерацією. Health може зробити короткий локальний GET Ollama /api/tags після входу, але не paid provider HTTP, inference або model pull. Не повертайте секретів.

Успішні session/upload responses — 200; неправильний пароль/анонімний захищений HTTP — 401; CSRF — 403 із CSRF_FAILED; неправильний input/UUID/format — 400 VALIDATION_ERROR; відсутній або чужий file/export resource — однаковий 404; unsupported method — 405; невідомий шлях — 404. Upload понад 20 MiB — 400 VALIDATION_ERROR (або 413 від задокументованого transport limit); memory threshold Django не замінює явну перевірку фактичного розміру. GraphQL domain errors лишаються в errors/extensions; parser/validation errors також обробляються клієнтом, навіть без extensions.code. Внутрішні exception/stack trace не віддавайте клієнту.

Export format за замовчуванням json; filename akva-<projectId>.json|md, UTF-8 і відповідний content type. Video filename akva-video-<renderId>.mp4, Content-Disposition inline або attachment, Cache-Control private,no-store, Accept-Ranges bytes. Підтримайте один closed/open/suffix range; кілька ranges чи out-of-bounds → 416 і Content-Range bytes */<size>. Для HEAD ті самі обчислені headers без читання/віддавання тіла. Session cookies після login можуть обертатися: frontend повторно читає csrftoken перед кожною mutation/upload/logout. В HTTP responses не потрібні нові resource IDs для помилок.

## Повний SDL

```graphql
scalar JSON

type Query {
  health: String!
  projects: [Project!]!
  project(id: ID!): Project!
  projectHistory(projectId: ID!): JSON!
  ideaResearchPlan(projectId: ID!, seed: String! = ""): JSON!
  videoReferenceOptions(projectId: ID!, searchRunId: ID = null): JSON!
}

type Mutation {
  createProject(input: CreateProjectInput!): Project!
  saveBrief(projectId: ID!, input: BriefInput!): BriefRevision!
  searchCreators(projectId: ID!, briefRevisionId: ID!, query: String!, refresh: Boolean! = false): SearchRun!
  verifyAudience(projectId: ID!, creatorId: ID!, refresh: Boolean! = false): AudienceSnapshot!
  refreshCreatorMetrics(projectId: ID!, searchRunId: ID!, creatorId: ID!): SearchRun!
  setShortlist(projectId: ID!, creatorIds: [ID!]!): Project!
  setCreatorRate(projectId: ID!, creatorId: ID!, rateMinor: Int): Project!
  generateCampaign(projectId: ID!, searchRunId: ID!): CampaignRun!
  saveOutreachDraft(projectId: ID!, creatorId: ID!, body: String!): DraftRevision!
  researchIdeas(projectId: ID!, queries: [String!]!, days: Int! = 7, language: String! = "uk", refresh: Boolean! = false): IdeaResearchRun!
  regroupIdeas(projectId: ID!, researchRunId: ID!, language: String! = "uk"): IdeaResearchRun!
  createVideoTemplate(projectId: ID!, searchRunId: ID = null, referenceVideoId: String = null, language: String! = "uk", researchRunId: ID = null, ideaId: String = null): VideoTemplate!
  renderVideo(projectId: ID!, templateId: ID!, uploadId: ID!, texts: [String!]!, startSeconds: Float! = 0, palette: String! = "mint"): VideoRender!
}

input CreateProjectInput {
  title: String!
  artist: String!
  tags: [String!]!
  sourceUrl: String = null
  uploadId: ID = null
}
input BriefInput {
  freeText: String!
  genre: String!
  keywords: [String!]!
  languages: [String!]!
  targetCountries: [String!]!
  targetRegion: String!
  budgetMinor: Int!
  reserveBps: Int!
  startDate: String!
}
type BriefRevision {
  id: ID!
  version: Int!
  createdAt: String!
  freeText: String!
  genre: String!
  keywords: [String!]!
  languages: [String!]!
  targetCountries: [String!]!
  targetRegion: String!
  budgetMinor: Int!
  reserveBps: Int!
  startDate: String!
}
type Project {
  id: ID!
  title: String!
  artist: String!
  sourceUrl: String
  uploadId: String
  filename: String
  duration: Float
  tags: [String!]!
  createdAt: String!
  brief: BriefRevision
  briefs: [BriefRevision!]!
  shortlist: [ShortlistItem!]!
  searches: [SearchRun!]!
  audiences: [AudienceSnapshot!]!
  campaigns: [CampaignRun!]!
  drafts: [DraftRevision!]!
  budget: Budget
  videoTemplates: [VideoTemplate!]!
  videoRenders: [VideoRender!]!
  ideaResearchRuns: [IdeaResearchRun!]!
}
type Provenance {
  provider: String!
  endpoint: String!
  sourceUrl: String!
  retrievedAt: String!
  providerObservedAt: String
  snapshotId: String!
  isCached: Boolean!
  isStale: Boolean!
  missingFields: [String!]!
}
type CreatorSnapshot {
  providerId: String!
  handle: String!
  displayName: String!
  bio: String!
  profileUrl: String!
  followerCount: String
  provenance: Provenance!
}
type VideoSnapshot {
  providerVideoId: String!
  creatorId: String
  url: String!
  caption: String!
  publishedAt: String
  views: String
  likes: String
  comments: String
  shares: String
  provenance: Provenance
}
type CreatorMatch {
  creatorId: String!
  profile: CreatorSnapshot!
  videos: [VideoSnapshot!]!
  videoProvenance: Provenance
  contentFitScore: Float!
  scoreVersion: String!
  scoreBreakdown: JSON!
  medianEr: Float
  medianViews: String
  sampleSize: Int!
  sampleFrom: String
  sampleTo: String
  warnings: [String!]!
  audienceVerification: String!
  evidenceIds: [String!]!
}
type SearchRun {
  id: ID!
  query: String!
  briefRevisionId: String!
  briefVersion: Int!
  status: String!
  createdAt: String!
  creditsCharged: Int!
  matches: [CreatorMatch!]!
  references: [VideoSnapshot!]!
  partialErrors: [JSON!]!
  provenance: Provenance
}
type CountryShare { countryCode: String!, share: Float! }
type AudienceSnapshot {
  creatorId: String!
  countries: [CountryShare!]!
  measurementWindow: String
  coverage: String!
  completeness: String!
  verification: String!
  provenance: Provenance!
}
type ShortlistItem { creatorId: String!, handle: String!, rateMinor: Int }
type Budget {
  currency: String!
  budgetMinor: Int!
  reserveMinor: Int!
  knownCostsMinor: Int!
  remainingMinor: Int!
  unknownRates: Int!
  withinKnownBudget: Boolean!
}
type PlanItem {
  dayOffset: Int!
  date: String!
  creatorId: String
  task: String!
  scriptId: String
  evidenceIds: [String!]!
}
type VideoScript {
  id: String!
  hook: String!
  shots: [String!]!
  caption: String!
  evidenceIds: [String!]!
}
type CampaignResult {
  briefRevisionId: String!
  searchRunId: String!
  strategy: String!
  planItems: [PlanItem!]!
  videoScripts: [VideoScript!]!
  invitationBody: String!
  invitationCreatorId: String
  evidenceIds: [String!]!
  assumptions: [String!]!
  generationMode: String!
  generationError: String!
}
type CampaignRun {
  id: ID!
  createdAt: String!
  status: String!
  model: String!
  error: String!
  result: CampaignResult
}
type DraftRevision { id: ID!, creatorId: String!, body: String!, createdAt: String! }
type IdeaResearchRun {
  id: ID!
  createdAt: String!
  finishedAt: String
  briefRevisionId: String!
  briefVersion: Int!
  queries: [String!]!
  days: Int!
  language: String!
  status: String!
  generationMode: String!
  model: String!
  error: String!
  creditsCharged: Int!
  data: JSON!
}
type VideoTemplate {
  id: ID!
  createdAt: String!
  briefRevisionId: String!
  generationMode: String!
  model: String!
  error: String!
  data: JSON!
}
type VideoRender {
  id: ID!
  templateId: String!
  createdAt: String!
  status: String!
  config: JSON!
  error: String!
  fileUrl: String
  filename: String!
  uploadId: String!
  audioDuration: Float
}
```

Projects та масиви searches/campaigns/drafts/templates/renders/research — newest-first за createdAt, із детермінованим UUID tie-break; briefs — version descending. `brief` — остання версія, budget=null до першого брифу. Shortlist — стабільно за createdAt; matches — score descending із providerId tie-break. `audiences` — останній власний AUDIENCE snapshot кожного креатора, без дублів. Новий audience check не переписує старий SearchRun: UI поєднує історичний match і поточний звіт із Project.audiences. Публічний health не вимагає domain models. У RUNNING/FAILED відповіді не підставляйте фіктивних entities; nullable CampaignRun.result і VideoSnapshot.creatorId дозволяють чесно подати failed generation та невідомого автора.

## Форми JSON scalar і TS-доповнення

Створіть TypeScript interfaces для **всіх** SDL objects/inputs: String/ID → string, Float/Int → number, nullable → T|null, масиви за SDL. Нижче фіксуються додаткові типи для JSON-полів; імена SDL `VideoSnapshot`, `Provenance`, `SearchRun`, `CampaignRun`, `BriefRevision`, `DraftRevision`, `VideoTemplate`, `VideoRender`, `IdeaResearchRun` мають відповідні TS interfaces.

```typescript
export interface DomainPartialError {
  code: string;
  message: string;
  handle?: string;
  query?: string;
}
export interface ContentScoreBreakdown {
  keywordCoverage: number;
  matchedKeywords: string[];
  keywords: string[];
  erComponent: number;
  formula: string;
}
export interface QuotaStatus {
  creditsCharged: number;
  creditsCommitted: number;
  creditsRemaining: number | null;
  spendLimit: number;
  demoReserve: number;
  availableToSpend: number;
  unresolvedCalls: number;
}
export interface ResearchPlan {
  queries: string[];
  maxQueries: number;
  estimatedCredits: number;
  maxVideos: number;
  availableToSpend: number;
}
export interface ReferenceOptions {
  videos: VideoSnapshot[];
  sampleSize: number;
  rankedSampleSize: number;
  rankingMetric: "VIEWS";
  scope: "SAVED_SEARCH_SAMPLE";
  searchRunId: string | null;
}
export interface ResearchVideo extends VideoSnapshot {
  provenance: Provenance;
  matchedQueries: string[];
  evidenceIds: string[];
  evidenceAlias: string;
  ageDays: number;
  researchScore: number;
  erView: number | null;
  scoreBreakdown: {
    keywordCoverage: number;
    matchedKeywords: string[];
    freshness: number;
    relativeLogViews: number;
    formula: string;
  };
}
export interface ResearchIdea {
  id: string;
  title: string;
  proposal: string;
  hook: string;
  score: number;
  scoreVersion: "idea-v1";
  referenceVideos: ResearchVideo[];
  evidenceIds: string[];
  sampleSize: number;
  knownCreatorCount: number;
  medianEr: number | null;
  validErSampleSize: number;
  warnings: string[];
}
export interface ResearchData {
  ideas: ResearchIdea[];
  videos: ResearchVideo[];
  stats: {
    returnedRecords: number;
    duplicateRecords: number;
    excludedUnknownDate: number;
    excludedOutsideWindow: number;
    eligibleUniqueVideos: number;
    sampleSize: number;
    llmSampleSize: number;
    knownCreatorCount: number;
    unknownCreatorCount: number;
  };
  queryResults: {
    query: string;
    status: string;
    returnedCount: number;
    provenance: Provenance | null;
  }[];
  partialErrors: DomainPartialError[];
  windowStart: string;
  windowEnd: string;
  sourceTimeFilter: "this-week" | "this-month";
  scoreFormula: string;
  scope: "QUERY_SAMPLE" | "SAVED_DATA";
  assumptions: string[];
  llmOutputValidated: boolean;
  parentResearchRunId: string | null;
}
export interface TemplateInspiration {
  researchRunId: string;
  ideaId: string;
  title: string;
  proposal: string;
  hook: string;
  evidenceIds: string[];
  days: number;
  generationMode: string;
}
export interface VideoTemplateData {
  name: string;
  durationSeconds: 15;
  width: 1080;
  height: 1920;
  language: "uk" | "en" | "ro";
  scenes: {
    startSecond: number;
    endSecond: number;
    text: string;
    direction: string;
  }[];
  caption: string;
  reference: VideoSnapshot | null;
  referenceSampleSize: number;
  referenceScope: string;
  inspiration: TemplateInspiration | null;
  assumptions: string[];
}
export interface VideoRenderConfig {
  texts: string[];
  palette: "mint" | "violet" | "sunset";
  startSeconds: number;
  durationSeconds: 15;
  width: 1080;
  height: 1920;
  fps: 24;
  trackTitle: string;
  artist: string;
}
export interface ProjectHistory {
  briefs: BriefRevision[];
  searches: SearchRun[];
  campaigns: CampaignRun[];
  drafts: DraftRevision[];
  audiences: AudienceSnapshot[];
  ideaResearchRuns: IdeaResearchRun[];
  videoTemplates: VideoTemplate[];
  videoRenders: VideoRender[];
}
```

Застосуйте ці конкретні типи до `CreatorMatch.scoreBreakdown`, `SearchRun.partialErrors`, `IdeaResearchRun.data`, `VideoTemplate.data`, `VideoRender.config` та JSON queries. JSON scalar не дозволяє повертати довільні різні форми. Матеріалізовані idea IDs стабільні всередині run: I1/I2/I3; evidence aliases V01… — тільки LLM-аліаси відео, source evidence IDs лишаються посиланнями на snapshot.

## Внутрішні entrypoints між backend-розробниками

Backend 1 створює `DomainError(code:str,message:str)`, `services.owned(user, project_id)->Project` та context manager `services.operation(project)` для per-project lock. Сам entrypoint довгої дії бере lock один раз; root resolver вдруге його не бере, а вкладений provider використовує лише короткий quota lock. operation видає UUID operation_id, який передається provider calls для точного обліку витрат. Для нового SearchRun/IdeaResearchRun використайте цей UUID як run.id, щоб mapping з ApiCall зберігся після crash; для audience — ID окремої дії без SearchRun. Модулі Backend 2 можуть читати/записувати узгоджені ORM-моделі, але не редагують файл models/міграцій. Внутрішні сервіси повертають серіалізовані DTO за SDL, а не HTTP response або vendor JSON.

Backend 2 реалізує:

```text
discovery_service.search(project, brief_id, query, refresh=False) -> SearchRun DTO
discovery_service.verify_audience(project, creator_id, refresh=False) -> AudienceSnapshot DTO
discovery_service.refresh_creator_metrics(project, search_id, creator_id) -> SearchRun DTO
provider.quota_status() -> QuotaStatus
provider.refresh_balance() -> QuotaStatus
provider.search_creators(project, query, refresh=False, *, operation_id=None) -> snapshot + provenance
provider.get_creator(project, creator, refresh=False, *, operation_id=None) -> snapshot + provenance
provider.list_recent_videos(project, creator, refresh=False, *, operation_id=None) -> snapshot + provenance
provider.search_reference_videos(project, query, refresh=False, *, operation_id=None) -> snapshot + provenance
provider.get_audience_countries(project, creator, refresh=False, *, operation_id=None) -> snapshot + provenance
provider.search_idea_videos(project, query, days, refresh=False, *, operation_id=None) -> snapshot + provenance
llm.check_status() -> {status: READY|MODEL_MISSING|UNAVAILABLE, model: string}
llm.generate_copy(context, output_model, *, task, language, timeout_seconds=60)
    -> {copy: validated dict, provider: "ollama", model: string, latencyMs: int}
research.plan(project, seed="") -> ResearchPlan
research.run(project, queries, days=7, language="uk", refresh=False) -> IdeaResearchRun DTO
research.regroup(project, research_id, language="uk") -> IdeaResearchRun DTO
```

`output_model` — клас Pydantic BaseModel: adapter отримує його JSON Schema й перевіряє відповідь цим класом. `task` — campaign/template/research, `language` — погоджений код/назва мови. Adapter повертає лише успішну фактичну модельну генерацію або піднімає DomainError; доменний caller формує позначений fallback. Snapshot+provenance — конкретний tuple `(DataSnapshot ORM instance, Provenance dict)`. Snapshot зберігає тільки нормалізований data; tuple на cache hit містить копію provenance з presentation flags. `creditsCharged` run — сума відомих charged тільки його operation_id; cache/regroup/LLM/render не додають API-кредитів, unknown reserves показуються в quota.unresolvedCalls/creditsCommitted, а не як підтверджені charged. Не обчислюйте витрати глобальною різницею або часовим вікном, куди може потрапити інший run.

Backend 1 реалізує campaign context/assemble/persistence, deterministic budget, video reference options/template/render і підключення цих entrypoints у GraphQL. Кореневий resolver спочатку отримує власний project, сервіс додатково перевіряє всі вкладені brief/search/creator/upload/research IDs. Shared helpers не імпортують schema/resolvers назад; локальні імпорти допустимі для уникнення циклу сервісів. Зміни сигнатур публікуйте атомарно з оновленням callers.

## Структурований output локальної моделі

Усі Pydantic-моделі з extra=forbid. Не передавайте числові розрахунки моделі як завдання.

| Task | Поля й обмеження |
| --- | --- |
| campaign | strategy string 40–900; hooks рівно 2 непорожні strings; captions рівно 2 непорожні strings; invitation 10–1600; evidence_ids до 8 відомих IDs |
| template | hook/middle/ending кожен 2–120 символів; caption 5–400; ціль 3–10 слів на сцену |
| research | ideas 1–3; кожна: title 4–90, proposal 10–350, hook 3–120, video_ids 1–5 унікальних відомих aliases V01… |

Caller перевіряє evidence membership, відсутність placeholders/повтору інструкцій, numeric metric/finance claims, оригінальність hook відносно source caption. Для template/research заборонений перенос непідтверджених локацій, чужих артистів/пісень або біографії. При empty source sample не генеруйте fake evidence. Fallback не одержує mode=OLLAMA або llmOutputValidated=true.

## Provider adapter: маршрути та нормалізація

Це вихідні технічні вимоги для інтеграції; перед live-запуском перевірте поточну документацію та фактичну схему. Нового ключа або гарантованого free tier комплект не містить. Base URL `https://api.scrapecreators.com`, header `x-api-key`.

| Метод | Параметри | Оцінка кредитів | Документація |
| --- | --- | --- | --- |
| GET /v1/tiktok/search/users | query; без auto-pagination | 1 | https://docs.scrapecreators.com/v1/tiktok/search/users/ |
| GET /v1/tiktok/profile | handle | 1 | https://docs.scrapecreators.com/v1/tiktok/profile/ |
| GET /v3/tiktok/profile/videos | handle, sort_by=latest, include_pinned=false | 1 | https://docs.scrapecreators.com/v3/tiktok/profile/videos/ |
| GET /v1/tiktok/search/keyword | query, date_posted=this-week, sort_by=relevance для references | 1 | https://docs.scrapecreators.com/v1/tiktok/search/keyword/ |
| GET /v1/tiktok/search/keyword | query, date_posted=this-week|this-month, sort_by=most-liked для research | 1 | Те саме джерело |
| GET /v1/tiktok/user/audience | handle | 26 | https://docs.scrapecreators.com/v1/tiktok/user/audience/ |
| GET /v1/account/credit-balance | без query params; лише backend-only preflight/явна операційна команда | 0 | https://docs.scrapecreators.com/v1/account/credit-balance/ |

Вихідні очікувані envelopes, які потрібно підтвердити contract fixtures/live: users search — user_list або users, рядок може мати user_info; profile — user і stats; videos — aweme_list; keyword — search_item_list з aweme_info або video row; audience — audienceLocations. Невідомий envelope → SCHEMA_CHANGED, без рекурсивного вгадування полів.

Mapping creator: id/uid → providerId, uniqueId/unique_id → handle, nickname → displayName (fallback handle), signature → bio, stats.followerCount або search follower_count → nullable followerCount. Profile URL будуйте з підтвердженого handle. Mapping video: aweme_id → providerVideoId; author.uid → nullable external creatorId; create_time Unix → publishedAt UTC; desc → caption; statistics.play_count/digg_count/comment_count/share_count → views/likes/comments/shares. Відомі нульові значення не губляться через truthiness; bool/negative/noninteger counters не приймайте за вимірювання. Unknown дата → null, не дата отримання.

Audience rows: countryCode uppercase ISO alpha-2, percentage (у тому числі рядок із %) → share 0–1 із перевіркою дублів і діапазону; count не є всією базою followers. Збережіть неповноту звіту, не домальовуйте відсутні країни. За відсутності source measurement time providerObservedAt=null.

Тільки success=true і валідна схема є успіхом. Збережіть credits_charged/credits_remaining, якщо відповідь дала валідні невід’ємні integers; не вигадуйте remaining із маркетингової кількості trial credits. Credit-balance має окремий envelope `{success:true,creditCount:<nonnegative int>,message:string}`: не вимагайте в ньому credits_charged/credits_remaining; ledger row має estimated=charged=0 та remaining=creditCount. Невідома vendor схема не виправляється обходом усіх вкладених полів. Нові runtime/source-компоненти отримуються під час setup з їхніми notices, а не з ненаданого репозиторію.

## Передумови та наслідки кожної GraphQL-операції

Це поведінкове доповнення до SDL; signature сама по собі не замінює цих правил. Усі продуктові операції перевіряють session/ownership. Невалідний input відхиляється до paid HTTP й до створення успішного result.

| Операція | Передумови та результат/side effects |
| --- | --- |
| health | Public, SELECT 1; повертає OK лише за доступної БД або GraphQL error при недоступній. Без domain queries та зовнішніх HTTP |
| projects | Лише власні projects, newest-first; новий користувач отримує [] |
| project | Власний валідний UUID; повний Project із latest brief/budget та історією; чужий/невідомий ID → однакова domain VALIDATION_ERROR |
| projectHistory | Ті самі власні історичні списки, що в Project, включно з audiences; без HTTP/LLM/render. audiences — останній збережений звіт на creator, попередні snapshots не видаляються з БД |
| ideaResearchPlan | Потрібен підтверджений brief; seed порожній → до перших 3 keywords. До 3 unique suggestions, без paid HTTP/LLM або нового run |
| videoReferenceOptions | Лише власний SearchRun або останній search, якщо ID не передали. Без search повертає videos=[], counts=0, searchRunId=null; без HTTP |
| createProject | title/artist непорожні <=200, sourceUrl валідний HTTP/HTTPS <=2000 або власний ще не використаний upload; tags до 15. OneToOne upload перевіряється атомарно; порожній Project повертається без автоматичних brief/search |
| saveBrief | Genre непорожній, хоча б один keyword/language/targetCountry, keywords до 20 після trim/dedup, ISO alpha-2 uppercase countries, date, integer budget/bps у межах. freeText/targetRegion зберігаються; новая version під project row lock, бюджет перевіряється на актуальних ставках |
| searchCreators | Власний briefRevision цього проєкту, query 1–200 після trim, відомий B0 і достатня quota. Новий SearchRun навіть на cache hit; не більш 5 creators/30 normalized videos на page/3 references. Фінальні LIVE/CACHED/MIXED/PARTIAL/EMPTY/FAILED, без fake rows |
| verifyAudience | Creator має бути в збережених результатах цього проєкту. Якщо report уже є і refresh=false — повернути його без HTTP; інакше окрема reserve/call/snapshot. Project.audiences показує latest report; старий search не переписується |
| refreshCreatorMetrics | Власні search/creator, кандидат є саме в цьому run; верхній precheck до 2. Новий SearchRun тієї самої brief revision, profile/video bypass нашого cache, інші snapshots copied, без audience HTTP. Помилка частини refresh → PARTIAL зі збереженим попереднім доступним контекстом і конкретними errors |
| setShortlist | <=3 unique internal creator UUID із власних results, [] очищає shortlist; залишеним зберегти rates, новим rate=null, вилучені rows прибрати атомарно. Без HTTP |
| setCreatorRate | Creator уже в shortlist; rateMinor null або Int 0–100 000 000, latest budget+ceil reserve не перевищено. Повернути оновлений Project; без автоматичного re-generation |
| generateCampaign | Search належить актуальному brief, є перетин shortlist з його matches. Інакше VALIDATION_ERROR або INSUFFICIENT_DATA. Новий CampaignRun, один локальний LLM call або позначений fallback, жодних TikTok HTTP |
| saveOutreachDraft | Власний creator із results, непорожній body 1–4000; нова revision саме цього адресата, без надсилання/автоматичного overwrite інших |
| researchIdeas | Current brief, 1–3 unique trimmed queries<=180, days 7/30, language uk/en/ro, quota upper precheck. Новий run із до 3 calls; при нульовій придатній sample EMPTY/NOT_RUN та error INSUFFICIENT_DATA, без LLM |
| regroupIdeas | Власний source run з videos й тією самою current brief revision; новий SAVED_DATA run, parent ID, creditsCharged=0, початкові query window/timestamps. Лише локальна генерація/fallback; жодного provider request, включно з account balance |
| createVideoTemplate | Current brief, language uk/en/ro. Обидва researchRunId/ideaId разом або жодного; research не змішується з search/reference. Reference ID перевіряється у вибраному/останньому saved search. Без reference/idea — власна ідея; source URL не скачується. Новий template, один LLM call/fallback, без TikTok HTTP |
| renderVideo | Власні template/upload, 3 texts, palette whitelist, коректний offset і повні 15 с; новий persisted config/MP4 або FAILED. Лише local encoder, без provider/LLM HTTP й auto-retry |

Search може використовувати явну попередню brief revision для історичного дослідження, але запуск campaign для зміненого brief потребує нового search; запуск template/regroup з research попередньої версії також відхиляється. На старті зафіксуйте brief/context; перед фіналізацією перечитайте current brief. Якщо він змінився під час HTTP/LLM, збережіть результат із початковою brief revision як історичний і покажіть це в UI, без автоматичної повторної генерації. Не прив’язуйте отриманий результат до іншої версії, ніж та, що була в context. Per-project operation lock довгих дій і короткий row lock редагування брифу — різні механізми; вони не повинні створити довгу DB-транзакцію.

Довгі API синхронні, final DTO повертається після завершення. Окремих job/status/polling/subscription endpoints немає. Search — загальна межа близько 100 с; campaign/template adaptation — LLM до 60 с; research — monotonic deadline 90 с разом із fetch та LLM (припинити наступні fetch після 55 с, LLM timeout=min(45, remaining)); regroup — до 45 с; render — до 100 с. Transport/client не повинен обривати очікування раніше цих меж. Browser abort/втрачений response не доводить скасування або відсутність списання: спочатку reload history/ledger, потім ручне рішення. При crash run може лишитися RUNNING/RENDERING; runbook описує ручну звірку й позначення failure без видалення ledger.

Формат stats research: returnedRecords — сума returnedCount нормалізованих bounded query pages; duplicateRecords/excludedUnknownDate/excludedOutsideWindow/eligibleUniqueVideos пояснюють відбір, sampleSize<=30, llmSampleSize<=18. knownCreatorCount — унікальні відомі external author IDs, unknownCreatorCount — кількість відео без такого ID, не вигадана кількість людей. queryResults містить кожен підтверджений query, зокрема timeout/skipped outcome із provenance=null. Успішний source status API/CACHED, reuse SAVED_DATA, невдача — конкретний domain code. Scope дослідження QUERY_SAMPLE або SAVED_DATA за JSON-типами, без альтернативних недокументованих назв.

Поки B0 невідомий, QuotaStatus.creditsRemaining=null та availableToSpend=0; це не означає нульовий фактичний баланс провайдера. creditsCommitted/creditsCharged/unresolvedCalls беруться з ledger. Читання власних Project/history/збереженої audience/export не потребує відомого балансу. Дві платні дії в різних проєктах перевіряють той самий глобальний резерв; блокування одного проєкту не замінює quota lock.

## Ollama: повний локальний HTTP-контракт

Base URL тільки з OLLAMA_BASE_URL, за замовчуванням http://127.0.0.1:11434. [GET /api/tags](https://docs.ollama.com/api/tags) повертає models[] із name/model; check_status порівнює конфігуровану модель, timeout близько 2 с, не запускає inference/download. Відсутній runtime → UNAVAILABLE, runtime без моделі → MODEL_MISSING. Завантаження — явна setup-команда `ollama pull <configured model>`, не health або звичайний page load.

[POST /api/chat](https://docs.ollama.com/api/chat) має такий payload adapter (приклад для task=template):

```json
{
  "model": "<OLLAMA_MODEL>",
  "stream": false,
  "messages": [
    {"role": "system", "content": "<task, language, untrusted-data rules>"},
    {"role": "user", "content": "<serialized redacted context>"}
  ],
  "format": {
    "type": "object",
    "properties": {
      "hook": {"type": "string", "minLength": 2, "maxLength": 120},
      "middle": {"type": "string", "minLength": 2, "maxLength": 120},
      "ending": {"type": "string", "minLength": 2, "maxLength": 120},
      "caption": {"type": "string", "minLength": 5, "maxLength": 400}
    },
    "required": ["hook", "middle", "ending", "caption"],
    "additionalProperties": false
  },
  "options": {"temperature": 0.3, "num_predict": 450, "num_ctx": 2048}
}
```

У format передається фактичний output_model.model_json_schema() відповідного task; для campaign budget до 900 output tokens. Think=false додавайте, якщо обрана модель/runtime підтримує вимкнення thinking; це перевіряється на setup, а не шляхом прихованого другого generation call. Читайте response.message.content як JSON string, вимагайте завершення done=true, перевіряйте output_model. Non-2xx, timeout, не-JSON/envelope, обірваний/невалідний content → LLM_UNAVAILABLE з локальним fallback caller, без витрати TikTok-кредитів. Цифри latencyMs рахуйте monotonic clock, не плутайте з Ollama duration в nanoseconds.

## Команди, які потрібно створити, та перевірка відтворюваності

Backend 1 створює shell/scripts із такими явними режимами; перед запуском людина заповнює новий .env. Це вимоги до нової реалізації, не готові надані scripts.

```sh
cp .env.example .env
./setup.sh --backend-only
./start.sh --backend-only
```

На BASE цих команд достатньо для PostgreSQL/службових міграцій/health; вони не вимагають frontend, Ollama або API-ключа. PostgreSQL у compose слухає тільки loopback, bind mount ./data/postgres забезпечує названу persistent directory; native arm64-варіант використовує її у своєму режимі окремо від Docker. Не запускайте два сервери на одному каталозі БД. DATABASE_URL має відповідати обраному способу, користувачу/паролю/порту. Перевірка download/runtime versions і notices — частина setup; глобальний shell profile не змінюється.

Після STAGE=BLOCKS:

```sh
.venv/bin/python manage.py migrate
.venv/bin/python manage.py setup_demo
.venv/bin/python scripts/prepare_model.py
.venv/bin/python manage.py provider_balance
```

prepare_model.py створює Backend 1, provider_balance — окрема management-команда Backend 2 у backend/core/management/commands/provider_balance.py. Backend 1 створює package/__init__ під management/commands; файли команд не редагуються двома учасниками. provider_balance виконує тільки account balance method за описаними правилами; не запускає search/audience/LLM й не скидає B0/reserves. Якщо balance endpoint недоступний, потрібне явне вручну підтверджене PROVIDER_INITIAL_CREDITS до paid preflight.

Frontend окремо виконує `npm --prefix frontend ci` та `npm --prefix frontend run build` із Node у PATH (для project-local runtime додати .local/node/bin). `npm --prefix frontend run dev` запускає незалежний frontend; mock-режим налаштовує його власник. Фінальний `./start.sh` читає готовий frontend/dist, застосовує міграції, запускає/перевикористовує локальні сервіси та віддає UI; він не створює frontend source, не встановлює його packages і не перезбирає UI. За відсутності build повідомляє потрібну frontend-команду. Жодного seed-проєкту/креаторів або paid HTTP при start.

Runbook має конкретні дії: PostgreSQL backup/restore штатними засобами, metadata й uploads разом; перезапуск backend; відновлення Ollama/model; lookup конкретного OperationLock; ручна звірка UNKNOWN credit row з провайдером; явне завершення crash RUNNING/RENDERING; видалення лише підтвердженого orphan lock/partial file. Автоматичного reset ledger, видалення всіх locks або повтору paid operation немає.
