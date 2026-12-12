import strawberry


@strawberry.type
class ProviderQuota:
    credits_charged: int
    credits_committed: int
    credits_remaining: int | None
    spend_limit: int
    credit_reserve: int
    available_to_spend: int
    unresolved_calls: int
