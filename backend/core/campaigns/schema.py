"""Campaign transport mapping for the public GraphQL schema."""

import strawberry
from strawberry.types import Info

from backend.core.api.graphql import domain_resolver, to_api
from backend.core.application import campaign_service
from backend.core.campaigns import types as dto
from backend.core.campaigns.serialization import campaign_payload


@strawberry.type
class CampaignsMutation:
    @strawberry.mutation
    @domain_resolver
    def generate_campaign(
        self, info: Info, project_id: strawberry.ID, search_run_id: strawberry.ID | None = None
    ) -> dto.CampaignRun:
        """Generate an authorized campaign and map its persisted record to the public DTO."""
        run = campaign_service().generate(info.context.request.user, project_id, search_run_id)
        return to_api(dto.CampaignRun, campaign_payload(run))
