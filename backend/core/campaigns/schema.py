"""Campaign transport mapping for the public GraphQL schema."""

import strawberry
from pydantic import ValidationError
from strawberry.types import Info

from backend.core.api.graphql import domain_resolver, input_dict, to_api
from backend.core.application import campaign_service, provider_caller
from backend.core.campaigns import types as dto
from backend.core.campaigns.editing import PostEdit
from backend.core.campaigns.planning import PlanOptions
from backend.core.campaigns.serialization import campaign_payload
from backend.core.campaigns.services import PlanVersion, refresh_post, save_post
from backend.core.common.validation import invalid


@strawberry.type
class CampaignsMutation:
    @strawberry.mutation
    @domain_resolver
    def generate_campaign(
        self,
        info: Info,
        project_id: strawberry.ID,
        search_run_id: strawberry.ID | None = None,
        options: dto.PlanOptionsInput | None = None,
    ) -> dto.CampaignRun:
        """Generate the opening batch from the selected brief and evidence."""
        try:
            preferences = (
                PlanOptions.model_validate(input_dict(options)) if options else PlanOptions()
            )
        except ValidationError:
            invalid("Check the goal, format, duration and production limits.")
        run = campaign_service().generate(
            info.context.request.user, project_id, search_run_id, preferences
        )
        return to_api(dto.CampaignRun, campaign_payload(run))

    @strawberry.mutation
    @domain_resolver
    def continue_campaign(
        self,
        info: Info,
        project_id: strawberry.ID,
        run_id: strawberry.ID,
        revision: int,
    ) -> dto.CampaignRun:
        """Generate the next bounded batch for a saved draft."""
        run = campaign_service().extend(
            info.context.request.user, PlanVersion(project_id, run_id, revision)
        )
        return to_api(dto.CampaignRun, campaign_payload(run))

    @strawberry.mutation
    @domain_resolver
    def save_campaign_post(
        self,
        info: Info,
        project_id: strawberry.ID,
        run_id: strawberry.ID,
        revision: int,
        script_id: str,
        edit: dto.PostEditInput,
    ) -> dto.CampaignRun:
        """Persist the author's changes to one script and publication slot."""
        try:
            update = PostEdit.model_validate(input_dict(edit))
        except ValidationError:
            invalid("Check the post status and fill each script field with up to 280 characters.")
        run = save_post(
            info.context.request.user, PlanVersion(project_id, run_id, revision), script_id, update
        )
        return to_api(dto.CampaignRun, campaign_payload(run))

    @strawberry.mutation
    @domain_resolver
    def regenerate_campaign_post(
        self,
        info: Info,
        project_id: strawberry.ID,
        run_id: strawberry.ID,
        revision: int,
        script_id: str,
    ) -> dto.CampaignRun:
        """Generate a fresh script for one unlocked post only."""
        run = campaign_service().regenerate(
            info.context.request.user, PlanVersion(project_id, run_id, revision), script_id
        )
        return to_api(dto.CampaignRun, campaign_payload(run))

    @strawberry.mutation
    @domain_resolver
    def refresh_campaign_post(
        self,
        info: Info,
        project_id: strawberry.ID,
        run_id: strawberry.ID,
        revision: int,
        script_id: str,
    ) -> dto.CampaignRun:
        """Refresh one published video's public counters through the credit ledger."""
        run = refresh_post(
            info.context.request.user,
            PlanVersion(project_id, run_id, revision),
            script_id,
            provider_caller,
        )
        return to_api(dto.CampaignRun, campaign_payload(run))
