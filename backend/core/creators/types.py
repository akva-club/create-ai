import strawberry
from strawberry.scalars import JSON

from backend.core.api.types import Provenance
from backend.core.videos.types import VideoSnapshot


@strawberry.type
class CreatorSnapshot:
    provider_id: str
    handle: str
    display_name: str
    bio: str
    profile_url: str
    follower_count: str | None
    following_count: str | None
    like_count: str | None
    verified: bool | None
    avatar_url: str | None
    provenance: Provenance


@strawberry.type
class CreatorMatch:
    creator_id: str
    profile: CreatorSnapshot
    videos: list[VideoSnapshot]
    video_provenance: Provenance | None
    content_fit_score: float
    score_version: str
    score_breakdown: JSON
    median_er: float | None
    median_views: str | None
    sample_size: int
    sample_from: str | None
    sample_to: str | None
    warnings: list[str]
    audience_verification: str
    evidence_ids: list[str]
    inactive: bool
    matched_directions: list[str]
    source_video_id: str | None


@strawberry.type
class ExcludedCreator:
    handle: str
    reasons: list[str]


@strawberry.type
class DiscoveryStats:
    video_count: int
    creator_count: int
    skipped_count: int
    page_count: int


@strawberry.input
class CreatorFiltersInput:
    active_days: int
    min_posts: int
    min_followers: int
    min_views: int
    min_er_percent: float
    exclude_seen: bool
    expanded: bool


@strawberry.type
class SearchRun:
    id: strawberry.ID
    query: str
    brief_revision_id: str
    brief_version: int
    status: str
    created_at: str
    credits_charged: int
    matches: list[CreatorMatch]
    excluded: list[ExcludedCreator]
    discovery: DiscoveryStats | None
    references: list[VideoSnapshot]
    partial_errors: list[JSON]
    provenance: Provenance | None


@strawberry.type
class SearchProgress:
    search_run_id: strawberry.ID
    query: str
    started_at: str
    stage: str
    candidates: int
    profiles: int
    enriched: int
    credits_charged: int


@strawberry.type
class CountryShare:
    country_code: str
    share: float


@strawberry.type
class AudienceSnapshot:
    creator_id: str
    countries: list[CountryShare]
    measurement_window: str | None
    coverage: str
    completeness: str
    verification: str
    provenance: Provenance


@strawberry.type
class CreatorPackageFields:
    creator_id: str
    rate_minor: int | None
    included: bool
    quote_minor: int | None
    posts: int
    deadline: str | None
    payment_status: str


@strawberry.type
class ShortlistItem(CreatorPackageFields):
    handle: str


@strawberry.input
class CreatorPackageInput(CreatorPackageFields):
    pass


@strawberry.type
class BudgetExpense:
    title: str
    category: str
    day: int
    amount_minor: int
    status: str


@strawberry.input
class BudgetExpenseInput(BudgetExpense):
    pass


@strawberry.type
class AllocationFields:
    creators: int
    ads: int
    production: int
    promo: int
    ad_cpm_minor: int | None
    sound_bps: int | None
    stream_bps: int | None


@strawberry.type
class BudgetPlan(AllocationFields):
    expenses: list[BudgetExpense]


@strawberry.input
class BudgetPlanInput(AllocationFields):
    expenses: list[BudgetExpenseInput]


@strawberry.input
class BudgetEditInput:
    version: str
    budget_minor: int
    reserve_bps: int
    plan: BudgetPlanInput
    packages: list[CreatorPackageInput]


@strawberry.type
class BudgetAdvice:
    strategy: str
    reason: str
    next_step: str


@strawberry.type
class Budget:
    version: str
    plan: BudgetPlan | None
    currency: str
    budget_minor: int
    reserve_minor: int
    known_costs_minor: int
    remaining_minor: int
    unknown_rates: int
    within_known_budget: bool
