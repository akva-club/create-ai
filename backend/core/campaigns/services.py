"""Campaign generation with explicit dependencies and persistent failure state."""

from backend.core.campaigns.assembly import assemble
from backend.core.campaigns.context import retrieve_context
from backend.core.campaigns.contracts import CampaignCopy
from backend.core.campaigns.copy import validate_copy
from backend.core.campaigns.models import CampaignRun
from backend.core.common.operations import operation
from backend.core.common.types import Actor, Identifier
from backend.core.errors import DomainError
from backend.core.integrations.ollama import CopyGenerator
from backend.core.projects.services import owned


class CampaignService:
    """Own authorization, generation, locking, and finalization of campaign runs."""

    GENERATION_TIMEOUT_SECONDS = 60

    def __init__(self, generator: CopyGenerator) -> None:
        """Reuse the supplied generator across operations within its configured lifetime."""
        self.generator = generator

    def generate(
        self, user: Actor, project_id: Identifier, search_id: Identifier | None = None
    ) -> CampaignRun:
        """Plan from the current brief and optional selected evidence, recording failed runs."""
        project = owned(user, project_id)
        with operation(project):
            context = retrieve_context(project, search_id)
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
                copy = validate_copy(generation.copy, context)
                latest = project.briefs.order_by("-version").first()
                result = assemble(
                    context,
                    copy,
                    stale=latest is None or str(latest.pk) != context.brief_revision_id,
                )
                updated = CampaignRun.objects.filter(pk=run.pk, status="RUNNING").update(
                    status="OLLAMA", result=result.model_dump(mode="json"), model=generation.model
                )
                if updated != 1:
                    raise DomainError("VALIDATION_ERROR", "Campaign run was already finalized.")
                run.refresh_from_db()
                return run
            except DomainError as error:
                CampaignRun.objects.filter(pk=run.pk, status="RUNNING").update(
                    status="FAILED", error=f"{error.code}: {error.message}"
                )
                raise
            finally:
                CampaignRun.objects.filter(pk=run.pk, status="RUNNING").update(
                    status="FAILED", error="INTERNAL_ERROR: Campaign generation did not complete."
                )
