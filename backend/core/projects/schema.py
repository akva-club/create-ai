import strawberry
from strawberry.scalars import JSON
from strawberry.types import Info

from backend.core.api.graphql import domain_resolver, input_dict, to_api
from backend.core.projects import services
from backend.core.projects import types as dto
from backend.core.projects.models import Project
from backend.core.projects.serialization import read_history, read_project
from backend.core.sessions.services import authenticated
from backend.core.videos.jobs import VideoJobs


@strawberry.type
class ProjectsQuery:
    @strawberry.field
    @domain_resolver
    def projects(self, info: Info) -> list[dto.Project]:
        """Projects."""
        user = info.context.request.user
        authenticated(user)
        return [
            to_api(dto.Project, read_project(user, project.id))
            for project in Project.objects.filter(owner=user)
        ]

    @strawberry.field
    @domain_resolver
    def project(self, info: Info, id: strawberry.ID) -> dto.Project:
        """Project."""
        return to_api(dto.Project, read_project(info.context.request.user, id))

    @strawberry.field
    @domain_resolver
    def project_history(self, info: Info, project_id: strawberry.ID) -> JSON:
        """Project history."""
        return read_history(info.context.request.user, project_id)


@strawberry.type
class ProjectsMutation:
    @strawberry.mutation
    @domain_resolver
    def create_project(self, info: Info, input: dto.CreateProjectInput) -> dto.Project:
        """Create a project with exactly one owned source; reject invalid or reused uploads."""
        user = info.context.request.user
        project = services.create_project(user, input_dict(input))
        # The video PC starts on the song now, so it is ready when the video section opens.
        VideoJobs.prepare_song(project)
        return to_api(dto.Project, read_project(user, project.id))
