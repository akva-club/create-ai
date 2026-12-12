from django.db import transaction

from backend.core.campaigns.models import CampaignRun
from backend.core.common.types import Actor, Identifier
from backend.core.common.validation import invalid
from backend.core.creators.services import result_creator
from backend.core.outreach.contracts import Recipient
from backend.core.outreach.models import DraftRevision
from backend.core.projects.models import Project
from backend.core.projects.services import owned


def greeting(creator: Recipient) -> str:
    """Build the deterministic English greeting for the selected creator."""
    return f"Hello, @{creator.handle.lstrip('@')}!"


def invitation_for(
    project: Project, creator_id: Identifier, campaign: CampaignRun | None = None
) -> str:
    """Recipient-specific editor seed. Never reuse another recipient's invitation."""
    creator = result_creator(project, creator_id)
    draft = project.drafts.filter(creator=creator).first()
    if draft:
        return draft.body
    if campaign is not None and campaign.project_id == project.id and campaign.result:
        result = campaign.result
        if result.get("invitationCreatorId") == str(creator.id):
            # The campaign caller supplies copy without a greeting; code owns the greeting.
            body = result.get("invitationBody", "").strip()
            if body.startswith(greeting(creator)):
                return body
            return f"{greeting(creator)}\n\n{body}".rstrip()
    return greeting(creator)


@transaction.atomic
def save_outreach_draft(
    user: Actor, project_id: Identifier, creator_id: Identifier, body: str
) -> DraftRevision:
    """Authorize the recipient and persist an unchanged nonblank draft revision."""
    project = owned(user, project_id, lock=True)
    creator = result_creator(project, creator_id)
    if not isinstance(body, str) or not body.strip() or not 1 <= len(body) <= 4000:
        invalid("A draft must contain between 1 and 4000 characters.")
    # Preserve the user's edit verbatim. Greeting is applied only to generated editor seeds.
    return DraftRevision.objects.create(project=project, creator=creator, body=body)
