import strawberry
from strawberry.types import Info

from backend.core.api.graphql import domain_resolver, to_api
from backend.core.application import credit_ledger
from backend.core.integrations.types import ProviderQuota
from backend.core.sessions.services import authenticated


@strawberry.type
class IntegrationsQuery:
    @strawberry.field
    @domain_resolver
    def provider_quota(self, info: Info) -> ProviderQuota:
        """Return provider credits from the local ledger; makes no provider call."""
        authenticated(info.context.request.user)
        return to_api(ProviderQuota, credit_ledger().status().to_dto())
