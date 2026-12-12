import strawberry


@strawberry.input
class BriefInput:
    free_text: str
    genre: str
    keywords: list[str]
    languages: list[str]
    target_countries: list[str]
    target_region: str
    budget_minor: int
    reserve_bps: int
    start_date: str


@strawberry.type
class BriefActions:
    creators: str
    plan: str
    budget: str
    video: str
    marketing: str


@strawberry.type
class BudgetEstimate:
    posts_per_market: int
    post_cap_minor: int
    production_minor: int
    promotion_minor: int
    rationale: str


@strawberry.type
class BriefRevision:
    id: strawberry.ID
    version: int
    promotion: str
    actions: BriefActions | None
    estimate: BudgetEstimate | None
    created_at: str
    free_text: str
    genre: str
    keywords: list[str]
    languages: list[str]
    target_countries: list[str]
    target_region: str
    budget_minor: int
    reserve_bps: int
    start_date: str
