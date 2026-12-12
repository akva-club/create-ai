import strawberry


@strawberry.type
class PlanItem:
    day_offset: int
    date: str
    creator_id: str | None
    task: str
    script_id: str | None
    evidence_ids: list[str]


@strawberry.type
class VideoScript:
    id: str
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


@strawberry.type
class CampaignRun:
    id: strawberry.ID
    created_at: str
    status: str
    model: str
    error: str
    result: CampaignResult | None
