import strawberry
from strawberry.types import Info

from backend.core.api.graphql import domain_resolver, to_api
from backend.core.creators import services
from backend.core.projects.serialization import read_project
from backend.core.projects.types import Project


@strawberry.type
class CreatorsMutation:
    @strawberry.mutation
    @domain_resolver
    def set_shortlist(
        self, info: Info, project_id: strawberry.ID, creator_ids: list[strawberry.ID]
    ) -> Project:
        """Atomically replace shortlist membership while retaining surviving rates and order."""
        user = info.context.request.user
        services.set_shortlist(user, project_id, creator_ids)
        return to_api(Project, read_project(user, project_id))

    @strawberry.mutation
    @domain_resolver
    def set_creator_rate(
        self,
        info: Info,
        project_id: strawberry.ID,
        creator_id: strawberry.ID,
        rate_minor: int | None = None,
    ) -> Project:
        """Lock the project and update one shortlisted rate within the current budget."""
        user = info.context.request.user
        services.set_creator_rate(user, project_id, creator_id, rate_minor)
        return to_api(Project, read_project(user, project_id))
