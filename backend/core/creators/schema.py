from dataclasses import asdict

import strawberry
from pydantic import ValidationError
from strawberry.types import Info

from backend.core.api.graphql import domain_resolver, to_api
from backend.core.api.serialization import presentation
from backend.core.application import copy_generator, creator_discovery, credit_ledger
from backend.core.creators import advisor, planning, services
from backend.core.creators.contracts import BudgetEdit
from backend.core.creators.directions import suggest_directions
from backend.core.creators.progress import search_progress
from backend.core.creators.selection import SearchFilters
from backend.core.creators.serialization import audience_payload, search_payload
from backend.core.creators.types import (
    AudienceSnapshot,
    BudgetAdvice,
    BudgetEditInput,
    CreatorFiltersInput,
    SearchProgress,
    SearchRun,
)
from backend.core.errors import DomainError
from backend.core.projects.serialization import read_project
from backend.core.projects.types import Project


@strawberry.type
class CreatorsQuery:
    @strawberry.field
    @domain_resolver
    def creator_search_progress(
        self, info: Info, project_id: strawberry.ID
    ) -> SearchProgress | None:
        """Return the project's creator search in progress, or null when none runs."""
        progress = search_progress(info.context.request.user, project_id, credit_ledger())
        return to_api(SearchProgress, progress)


@strawberry.type
class CreatorsMutation:
    @strawberry.mutation
    @domain_resolver
    def apply_budget(
        self, info: Info, project_id: strawberry.ID, input: BudgetEditInput
    ) -> Project:
        """Save the complete validated draft and return the current project."""
        user = info.context.request.user
        try:
            edit = BudgetEdit.model_validate(asdict(input))
        except ValidationError as error:
            raise DomainError(
                "VALIDATION_ERROR", "Check the budget split, costs and dates."
            ) from error
        planning.apply_budget(user, project_id, edit)
        return to_api(Project, read_project(user, project_id))

    @strawberry.mutation
    @domain_resolver
    def recommend_budget(self, info: Info, project_id: strawberry.ID, version: str) -> BudgetAdvice:
        """Request one strategy suggestion without saving or initiating a search."""
        advice = advisor.recommend(info.context.request.user, project_id, version, copy_generator)
        return BudgetAdvice(**advice.model_dump())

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

    @strawberry.mutation
    @domain_resolver
    def suggest_creator_directions(
        self, info: Info, project_id: strawberry.ID, seed: str
    ) -> list[str]:
        """Suggest editable topics without spending provider credits."""
        return suggest_directions(info.context.request.user, project_id, seed, copy_generator)

    @strawberry.mutation
    @domain_resolver
    def search_creators(
        self,
        info: Info,
        project_id: strawberry.ID,
        query: str,
        filters: CreatorFiltersInput | None = None,
    ) -> SearchRun:
        """Search recent posts and qualify authors under the selected credit ceiling."""
        try:
            criteria = SearchFilters.model_validate(asdict(filters) if filters else {})
        except ValidationError as error:
            raise DomainError("VALIDATION_ERROR", "Check the creator search limits.") from error
        run = creator_discovery().search(info.context.request.user, project_id, query, criteria)
        return to_api(SearchRun, presentation(search_payload(run)))

    @strawberry.mutation
    @domain_resolver
    def verify_audience(
        self, info: Info, project_id: strawberry.ID, creator_id: strawberry.ID, refresh: bool
    ) -> AudienceSnapshot:
        """Return a result creator's audience estimate, buying one when needed or refreshed."""
        snapshot = creator_discovery().verify_audience(
            info.context.request.user, project_id, creator_id, refresh
        )
        return to_api(AudienceSnapshot, presentation(audience_payload(snapshot)))

    @strawberry.mutation
    @domain_resolver
    def refresh_creator_metrics(
        self,
        info: Info,
        project_id: strawberry.ID,
        search_run_id: strawberry.ID,
        creator_id: strawberry.ID,
    ) -> SearchRun:
        """Save a copy of a search with one creator's profile and videos refetched."""
        run = creator_discovery().refresh_metrics(
            info.context.request.user, project_id, search_run_id, creator_id
        )
        return to_api(SearchRun, presentation(search_payload(run)))
