from collections.abc import Sequence

from django.db import transaction

from backend.core.common.types import Actor, Identifier
from backend.core.common.validation import identifier, integer, invalid
from backend.core.creators.budget import allocation, enforce_budget, latest_budget
from backend.core.creators.models import Creator, ShortlistItem
from backend.core.projects.models import Project
from backend.core.projects.services import owned


def result_creator(project: Project, creator_id: Identifier) -> Creator:
    """Require creator membership in the selected project's saved search results."""
    creator_id = identifier(creator_id)
    # Membership comes from this project's persisted matches, never the global Creator table.
    if not project.searches.filter(
        result__matches__contains=[{"creatorId": str(creator_id)}]
    ).exists():
        invalid("The creator is absent from this project's results.")
    creator = Creator.objects.filter(pk=creator_id).first()
    if creator is None:
        invalid()
    return creator


@transaction.atomic
def set_shortlist(
    user: Actor, project_id: Identifier, creator_ids: Sequence[Identifier]
) -> Project:
    """Atomically replace shortlist membership while retaining surviving rates and order."""
    project = owned(user, project_id, lock=True)
    ids = [identifier(value) for value in creator_ids]
    if len(ids) > 3 or len(set(ids)) != len(ids):
        invalid("The shortlist supports up to three unique creators.")
    creators = [result_creator(project, value) for value in ids]
    old = {item.creator_id: item for item in project.shortlist.all()}
    if any(
        item.payment_status in {"Committed", "Paid"} and key not in ids for key, item in old.items()
    ):
        invalid("Update the creator's payment status in Budget before removing them.")
    enforce_budget(
        project.briefs.first(),
        [old[key] for key in ids if key in old],
        allocation(latest_budget(project)),
    )
    project.shortlist.exclude(creator_id__in=ids).delete()
    for creator in creators:
        if creator.id not in old:
            ShortlistItem.objects.create(project=project, creator=creator, rate_minor=None)
    return project


@transaction.atomic
def set_creator_rate(
    user: Actor, project_id: Identifier, creator_id: Identifier, rate_minor: int | None
) -> Project:
    """Lock the project and update one shortlisted rate within the current budget."""
    project = owned(user, project_id, lock=True)
    if rate_minor is not None:
        integer(rate_minor)
    creator_id = identifier(creator_id)
    items = list(project.shortlist.all())
    item = next((item for item in items if item.creator_id == creator_id), None)
    if item is None:
        invalid("The creator must be in the shortlist.")
    if rate_minor is None and item.payment_status in {"Committed", "Paid"}:
        invalid("An agreed rate is required for this payment status.")
    item.rate_minor = rate_minor
    enforce_budget(project.briefs.first(), items, allocation(latest_budget(project)))
    item.save(update_fields=["rate_minor"])
    return project
