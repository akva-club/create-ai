import strawberry


@strawberry.type
class Provenance:
    provider: str
    endpoint: str
    source_url: str
    retrieved_at: str
    provider_observed_at: str | None
    snapshot_id: str
    is_cached: bool
    is_stale: bool
    missing_fields: list[str]
