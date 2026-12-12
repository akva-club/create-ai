"""Compose the public GraphQL schema from domain query and mutation types."""

import strawberry

from backend.core.briefs.schema import BriefsMutation
from backend.core.campaigns.schema import CampaignsMutation
from backend.core.creators.schema import CreatorsMutation
from backend.core.health import HealthQuery
from backend.core.outreach.schema import OutreachMutation
from backend.core.projects.schema import ProjectsMutation, ProjectsQuery
from backend.core.research.schema import ResearchMutation, ResearchQuery


@strawberry.type
class Query(HealthQuery, ProjectsQuery, ResearchQuery):
    pass


@strawberry.type
class Mutation(
    ProjectsMutation,
    BriefsMutation,
    CreatorsMutation,
    CampaignsMutation,
    OutreachMutation,
    ResearchMutation,
):
    pass


schema = strawberry.Schema(query=Query, mutation=Mutation)
