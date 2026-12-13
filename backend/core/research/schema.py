import strawberry
from strawberry.types import Info

from backend.core.api.graphql import domain_resolver, to_api
from backend.core.api.serialization import presentation
from backend.core.application import idea_research
from backend.core.research.planning import MAX_QUERIES
from backend.core.research.sampling import MAX_SAMPLE
from backend.core.research.serialization import research_payload
from backend.core.research.services import IdeaResearch
from backend.core.research.types import IdeaResearchPlan, IdeaResearchRun


@strawberry.type
class ResearchQuery:
    @strawberry.field
    @domain_resolver
    def idea_research_plan(
        self, info: Info, project_id: strawberry.ID, queries: list[str], days: int
    ) -> IdeaResearchPlan:
        """Estimate research credits; with no queries, suggest them from the latest brief."""
        plan = IdeaResearch.plan(info.context.request.user, project_id, queries, days)
        return IdeaResearchPlan(
            queries=plan.queries,
            max_queries=MAX_QUERIES,
            estimated_credits=plan.credit_bound,
            max_videos=MAX_SAMPLE,
        )


@strawberry.type
class ResearchMutation:
    @strawberry.mutation
    @domain_resolver
    def run_idea_research(
        self, info: Info, project_id: strawberry.ID, queries: list[str], days: int
    ) -> IdeaResearchRun:
        """Fetch keyword pages and generate validated ideas for the latest brief."""
        run = idea_research().run(info.context.request.user, project_id, queries, days)
        return to_api(IdeaResearchRun, presentation(research_payload(run)))

    @strawberry.mutation
    @domain_resolver
    def regroup_idea_research(
        self, info: Info, project_id: strawberry.ID, research_run_id: strawberry.ID
    ) -> IdeaResearchRun:
        """Generate new ideas from a saved research sample without provider calls."""
        run = idea_research().regroup(info.context.request.user, project_id, research_run_id)
        return to_api(IdeaResearchRun, presentation(research_payload(run)))
