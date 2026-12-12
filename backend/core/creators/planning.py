"""Apply the entire budget draft as one versioned project edit."""

from django.db import transaction

from backend.core.briefs.services import append_brief
from backend.core.common.types import Actor, Identifier
from backend.core.common.validation import invalid
from backend.core.creators.budget import budget_version, enforce_budget, latest_budget
from backend.core.creators.contracts import BudgetEdit
from backend.core.creators.models import BudgetRevision, ShortlistItem
from backend.core.errors import DomainError
from backend.core.projects.services import owned


@transaction.atomic
def apply_budget(user: Actor, project_id: Identifier, edit: BudgetEdit) -> None:
    """Reject stale or partial edits and save rates, limits and expenses together."""
    project = owned(user, project_id, lock=True)
    brief = project.briefs.first()
    items = list(project.shortlist.all())
    if not brief or edit.version != budget_version(brief, latest_budget(project), items):
        raise DomainError("STALE_BUDGET", "The budget changed. Reload before applying your edit.")
    packages = {package.creator_id: package for package in edit.packages}
    if len(packages) != len(edit.packages) or packages.keys() != {i.creator_id for i in items}:
        invalid("Include each shortlisted creator exactly once.")
    for item in items:
        package = packages[item.creator_id]
        item.included = package.included
        item.rate_minor = package.rate_minor
        item.quote_minor = package.quote_minor
        item.deadline = package.deadline
        item.payment_status = package.payment_status
        item.posts = package.posts
    ShortlistItem.objects.bulk_update(
        items, ["included", "rate_minor", "quote_minor", "deadline", "payment_status", "posts"]
    )
    if (edit.budget_minor, edit.reserve_bps) != (
        brief.data["budgetMinor"],
        brief.data["reserveBps"],
    ):
        data = {**brief.data, "budgetMinor": edit.budget_minor, "reserveBps": edit.reserve_bps}
        if "actions" in data:
            data["actions"] = {
                **data["actions"],
                "budget": "Confirm quotes in Budget before committing funds.",
            }
        brief = append_brief(project, data, edit.plan)
    else:
        enforce_budget(brief, items, edit.plan)
    BudgetRevision.objects.create(
        brief=brief,
        plan=edit.plan.model_dump(mode="json", by_alias=True),
        packages=[package.model_dump(mode="json", by_alias=True) for package in edit.packages],
    )
