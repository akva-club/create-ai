"""Apply the entire budget draft as one versioned project edit."""

from django.db import transaction

from backend.core.briefs.services import append_brief
from backend.core.common.types import Actor, Identifier
from backend.core.common.validation import invalid
from backend.core.creators.budget import (
    allocation,
    budget_version,
    enforce_budget,
    latest_budget,
)
from backend.core.creators.contracts import Allocation, BudgetEdit, CreatorPackage, Split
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


@transaction.atomic
def apply_split(user: Actor, project_id: Identifier, split: Split) -> None:
    """Replace only the four category shares, keeping expenses, assumptions and packages.

    Raises VALIDATION_ERROR when the brief is missing or known costs exceed a new ceiling.
    """
    project = owned(user, project_id, lock=True)
    brief = project.briefs.first()
    if brief is None:
        invalid("Save the project brief before budgeting.")
    items = list(project.shortlist.all())
    current = allocation(latest_budget(project))
    kept = (
        current.model_dump(exclude=set(Split.model_fields))
        if current
        else {"expenses": [], "ad_cpm_minor": None, "sound_bps": None, "stream_bps": None}
    )
    plan = Allocation.model_validate({**kept, **split.model_dump()})
    enforce_budget(brief, items, plan)
    BudgetRevision.objects.create(
        brief=brief,
        plan=plan.model_dump(mode="json", by_alias=True),
        packages=[
            CreatorPackage(
                creator_id=item.creator_id,
                included=item.included,
                quote_minor=item.quote_minor,
                rate_minor=item.rate_minor,
                deadline=item.deadline,
                posts=item.posts,
                payment_status=item.payment_status,
            ).model_dump(mode="json", by_alias=True)
            for item in items
        ],
    )
