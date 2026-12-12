import strawberry
from strawberry.types import Info

from backend.core.api.graphql import domain_resolver, to_api
from backend.core.outreach import services
from backend.core.outreach import types as dto
from backend.core.outreach.serialization import draft_payload


@strawberry.type
class OutreachMutation:
    @strawberry.mutation
    @domain_resolver
    def save_outreach_draft(
        self, info: Info, project_id: strawberry.ID, creator_id: strawberry.ID, body: str
    ) -> dto.DraftRevision:
        """Authorize the recipient and persist an unchanged nonblank draft revision."""
        draft = services.save_outreach_draft(
            info.context.request.user, project_id, creator_id, body
        )
        return to_api(dto.DraftRevision, draft_payload(draft))
