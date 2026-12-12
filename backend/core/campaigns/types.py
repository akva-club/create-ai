import strawberry


@strawberry.type
class PlanOptions:
    goal: str
    stage: str
    format: str
    days: int
    posts_per_week: int
    minutes_per_post: int
    resources: str
    research_run_id: str | None
    collaborations: bool
    start_date: str | None


@strawberry.input
class PlanOptionsInput(PlanOptions):
    pass


@strawberry.input
class PostEditInput:
    date: str
    task: str
    hook: str
    alternate_hook: str
    shots: list[str]
    caption: str
    cta: str
    hypothesis: str
    status: str
    locked: bool
    video_url: str | None


@strawberry.type
class PostObservation:
    observed_at: str
    published_at: str
    views: str
    likes: str | None
    comments: str | None
    shares: str | None


@strawberry.type
class PlanLearning:
    direction: str
    task: str
    hook: str
    metric: str
    sample_size: int
    age_hours: int


@strawberry.type
class PlanItem:
    day_offset: int
    date: str
    creator_id: str | None
    task: str
    script_id: str | None
    direction: str | None
    research_idea_id: str | None
    metric: str | None
    status: str | None
    locked: bool | None
    video_url: str | None
    observation: PostObservation | None
    evidence_ids: list[str]


@strawberry.type
class VideoScript:
    id: str
    alternate_hook: str | None
    cta: str | None
    hypothesis: str | None
    hook: str
    shots: list[str]
    caption: str
    evidence_ids: list[str]


@strawberry.type
class CampaignResult:
    brief_revision_id: str
    search_run_id: str | None
    strategy: str
    plan_items: list[PlanItem]
    video_scripts: list[VideoScript]
    invitation_body: str | None
    invitation_creator_id: str | None
    evidence_ids: list[str]
    assumptions: list[str]
    generation_mode: str
    generation_error: str
    options: PlanOptions | None
    revision: int | None
    target_posts: int | None
    marketing_used: bool | None
    learning: PlanLearning | None


@strawberry.type
class CampaignRun:
    id: strawberry.ID
    created_at: str
    status: str
    model: str
    error: str
    result: CampaignResult | None
