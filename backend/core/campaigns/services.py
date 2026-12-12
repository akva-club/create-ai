"""Campaign generation, resumable batches and revision-checked publication updates."""

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import UUID

from pydantic import ValidationError

from backend.core.campaigns.assembly import assemble, publication_copy
from backend.core.campaigns.context import retrieve_context
from backend.core.campaigns.contracts import (
    CampaignCopy,
    CampaignResult,
    ContextBundle,
    PlanItem,
    PostBatch,
    VideoScript,
)
from backend.core.campaigns.copy import validate_copy
from backend.core.campaigns.editing import PostEdit, edit_post, replace_post
from backend.core.campaigns.models import CampaignRun
from backend.core.campaigns.performance import measure, project_learning
from backend.core.campaigns.planning import BATCH_SIZE, PlanOptions
from backend.core.common.operations import operation
from backend.core.common.types import Actor, Identifier
from backend.core.common.validation import identifier, invalid
from backend.core.errors import DomainError
from backend.core.integrations.ollama import CopyGenerator
from backend.core.integrations.scrapecreators.calls import AccountedCaller
from backend.core.marketing.evidence import TrendEvidence
from backend.core.projects.services import owned


@dataclass(frozen=True)
class PlanVersion:
    """Identify a saved plan and the exact revision the author is looking at."""

    project_id: Identifier
    run_id: Identifier
    revision: int


@dataclass(frozen=True)
class ActivePlan:
    """One authorized mutation within the project's operation lock."""

    run: CampaignRun
    result: CampaignResult
    operation_id: UUID

    def context(self) -> ContextBundle:
        """Restore immutable generation inputs, checking all persisted identities."""
        try:
            context = ContextBundle.model_validate_json(json.dumps(self.run.context))
        except ValidationError as error:
            raise DomainError("INVALID_STORED_DATA", "Invalid saved plan inputs.") from error
        if (
            context.project_id != str(self.run.project_id)
            or context.brief_revision_id != str(self.run.brief_id)
            or context.search_run_id != (str(self.run.search_id) if self.run.search_id else None)
            or context.options != self.result.options
        ):
            invalid("Saved inputs do not match this plan.")
        return context

    def post(self, script_id: str) -> tuple[PlanItem, VideoScript]:
        """Only completed plans may be edited by a script identity within the run."""
        item = next((p for p in self.result.planItems if p.scriptId == script_id), None)
        script = next((s for s in self.result.videoScripts if s.id == script_id), None)
        if self.run.status != "OLLAMA" or item is None or script is None:
            invalid("Select a post from a completed plan.")
        return item, script


@contextmanager
def active_plan(user: Actor, version: PlanVersion) -> Iterator[ActivePlan]:
    """Serialize mutations and reject stale edits before any inference or provider call."""
    project = owned(user, version.project_id)
    with operation(project) as operation_id:
        run = project.campaigns.filter(pk=identifier(version.run_id)).first()
        if not run or not run.result or not run.result.get("options"):
            invalid("Choose an editable plan in this project.")
        latest = project.briefs.first()
        if not latest or latest.pk != run.brief_id:
            raise DomainError("STALE_BRIEF", "The brief changed. Generate a new plan.")
        if run.result.get("revision") != version.revision:
            raise DomainError("STALE_PLAN", "This plan changed. Reload before editing.")
        try:
            result = CampaignResult.model_validate(run.result)
        except ValidationError as error:
            raise DomainError("INVALID_STORED_DATA", "Invalid saved plan.") from error
        yield ActivePlan(run, result, operation_id)


def persist(run: CampaignRun, result: CampaignResult, model: str) -> CampaignRun:
    """Atomically publish a complete batch without overwriting concurrent changes."""
    query = CampaignRun.objects.filter(pk=run.pk, status=run.status)
    if run.result:
        query = query.filter(result__revision=run.result["revision"])
    updated = query.update(
        status="OLLAMA" if len(result.planItems) == result.targetPosts else "DRAFT",
        result=result.model_dump(mode="json"),
        model=model,
    )
    if updated != 1:
        raise DomainError("STALE_PLAN", "The plan changed before this update was saved.")
    run.refresh_from_db()
    return run


def save_post(
    user: Actor,
    version: PlanVersion,
    script_id: str,
    edit: PostEdit,
) -> CampaignRun:
    """Apply a manual edit without invoking a generator or a provider."""
    with active_plan(user, version) as plan:
        item, script = plan.post(script_id)
        return persist(plan.run, edit_post(plan.result, item, script, edit), plan.run.model)


def refresh_post(
    user: Actor,
    version: PlanVersion,
    script_id: str,
    caller: Callable[[], AccountedCaller],
) -> CampaignRun:
    """Update only a linked published post using a paid, ledger-accounted lookup."""
    with active_plan(user, version) as plan:
        item, script = plan.post(script_id)
        if item.status != "Published" or not item.videoUrl:
            invalid("Save a published TikTok URL before fetching metrics.")
        observation = measure(caller(), plan.run.project, plan.operation_id, item.videoUrl)
        measured = item.model_copy(update={"observation": observation})
        updated = replace_post(plan.result, measured, script)
        learning = project_learning(
            plan.run.project, updated.options.goal, measured=updated, run_id=plan.run.pk
        )
        return persist(plan.run, updated.model_copy(update={"learning": learning}), plan.run.model)


class CampaignService:
    """Perform exactly one bounded generation per explicit request."""

    GENERATION_TIMEOUT_SECONDS = 60

    def __init__(self, generator: CopyGenerator) -> None:
        """Reuse the configured provider for each plan generation and rewrite."""
        self.generator = generator

    def generate(
        self,
        user: Actor,
        project_id: Identifier,
        search_id: Identifier | None = None,
        options: PlanOptions | None = None,
    ) -> CampaignRun:
        """Generate the first batch and record failures without substituting a result."""
        project = owned(user, project_id)
        with operation(project):
            context = retrieve_context(project, search_id, options)
            run = CampaignRun.objects.create(
                project=project,
                search_id=context.search_run_id,
                brief_id=context.brief_revision_id,
                context=context.model_dump(mode="json"),
                status="RUNNING",
            )
            try:
                generation = self.generator.generate(
                    context.copy_context(),
                    CampaignCopy,
                    task="campaign",
                    timeout_seconds=self.GENERATION_TIMEOUT_SECONDS,
                )
                validate_copy(generation.copy, context, min(BATCH_SIZE, len(context.slots)))
                latest = project.briefs.first()
                result = assemble(
                    context,
                    generation.copy,
                    stale=not latest or str(latest.pk) != context.brief_revision_id,
                )
                return persist(run, result, generation.model)
            except DomainError as error:
                CampaignRun.objects.filter(pk=run.pk, status="RUNNING").update(
                    status="FAILED", error=f"{error.code}: {error.message}"
                )
                raise
            finally:
                CampaignRun.objects.filter(pk=run.pk, status="RUNNING").update(
                    status="FAILED", error="INTERNAL_ERROR: Campaign generation did not complete."
                )

    def extend(self, user: Actor, version: PlanVersion) -> CampaignRun:
        """Resume the next unsaved batch, keeping a valid draft intact on failure."""
        with active_plan(user, version) as plan:
            context = plan.context()
            done = len(plan.result.planItems)
            slots = context.slots[done : done + BATCH_SIZE]
            if plan.run.status != "DRAFT" or not slots:
                invalid("This plan has no remaining posts.")
            generation = self.generator.generate(
                context.copy_context(slots, plan.result),
                PostBatch,
                task="campaign posts",
                timeout_seconds=self.GENERATION_TIMEOUT_SECONDS,
            )
            validate_copy(generation.copy, context, len(slots), plan.result)
            result = assemble(context, generation.copy, plan.result)
            return persist(plan.run, result, generation.model)

    def regenerate(self, user: Actor, version: PlanVersion, script_id: str) -> CampaignRun:
        """Adapt exactly one editable post to the latest comparable published observations."""
        with active_plan(user, version) as plan:
            item, _ = plan.post(script_id)
            if item.locked or item.status == "Published":
                invalid("Only unpublished, unlocked posts can be regenerated.")
            context = plan.context()
            learning = project_learning(plan.run.project, context.options.goal)
            context = context.model_copy(
                update={
                    "learning": learning,
                    "trend_examples": TrendEvidence.read(plan.run.brief).examples(),
                }
            )
            index = next(i for i, s in enumerate(plan.result.videoScripts) if s.id == script_id)
            slot = context.slots[index].model_copy(update={"offset": item.dayOffset})
            generation = self.generator.generate(
                context.copy_context([slot], plan.result),
                PostBatch,
                task="campaign variation",
                timeout_seconds=self.GENERATION_TIMEOUT_SECONDS,
            )
            validate_copy(generation.copy, context, 1, plan.result)
            revised, script = publication_copy(
                slot, generation.copy.posts[0], script_id, item.date, context
            )
            result = replace_post(plan.result, revised, script).model_copy(
                update={"learning": learning}
            )
            return persist(plan.run, result, generation.model)
