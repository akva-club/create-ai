import strawberry
from strawberry.types import Info

from backend.core.api.graphql import domain_resolver, input_dict, to_api
from backend.core.briefs import services
from backend.core.briefs import types as dto
from backend.core.briefs.serialization import brief_payload


@strawberry.type
class BriefsMutation:
    @strawberry.mutation
    @domain_resolver
    def save_brief(
        self, info: Info, project_id: strawberry.ID, input: dto.BriefInput
    ) -> dto.BriefRevision:
        """Lock the project and append a validated brief revision within the current budget."""
        brief = services.save_brief(info.context.request.user, project_id, input_dict(input))
        return to_api(dto.BriefRevision, brief_payload(brief))
