import strawberry


@strawberry.type
class DraftRevision:
    id: strawberry.ID
    creator_id: str
    body: str
    created_at: str
