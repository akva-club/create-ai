"""Campaign spending limits, persisted allocation and concurrency token."""

import hashlib
from collections.abc import Sequence

from pydantic import ValidationError

from backend.core.briefs.contracts import BriefData
from backend.core.briefs.models import BriefRevision
from backend.core.common.validation import invalid
from backend.core.creators.contracts import Allocation, BudgetData
from backend.core.creators.models import BudgetRevision, ShortlistItem
from backend.core.errors import DomainError
from backend.core.projects.models import Project


def latest_budget(project: Project) -> BudgetRevision | None:
    """Find the last applied split, carried forward across edits to the same release."""
    return BudgetRevision.objects.filter(brief__project=project).first()


def allocation(revision: BudgetRevision | None) -> Allocation | None:
    """Read only validated spending data from storage."""
    if revision is None:
        return None
    try:
        return Allocation.model_validate(revision.plan)
    except ValidationError as error:
        raise DomainError("INVALID_STORED_DATA", "Invalid campaign allocation.") from error


def spendable(data: BriefData) -> int:
    """Return post-reserve cents, rounding fractional reserve cents up."""
    return data["budgetMinor"] * (10000 - data["reserveBps"]) // 10000


def funded_categories(plan: Allocation | None, data: BriefData) -> list[str] | None:
    """Expose qualitative funding choices without sending exact prices for generation."""
    if plan is None:
        return None
    return [key for key, amount in plan.limits(spendable(data)).items() if amount]


def budget_version(
    brief: BriefRevision, revision: BudgetRevision | None, items: Sequence[ShortlistItem]
) -> str:
    """Detect other planner saves, chat edits, shortlist replacements and individual rate edits."""
    state = (
        brief.pk,
        revision.pk if revision else None,
        [(item.pk, item.rate_minor) for item in items],
    )
    return hashlib.sha256(str(state).encode()).hexdigest()


def package_cost(item: ShortlistItem) -> int | None:
    """Use a package rate when available, otherwise provision its quoted cost."""
    return item.rate_minor if item.rate_minor is not None else item.quote_minor


def budget_for(
    brief: BriefRevision | None, rates: Sequence[int | None], plan: Allocation | None = None
) -> BudgetData | None:
    """Count each selected package and expense once, preserving unknowns and free offers."""
    if brief is None:
        return None
    total = brief.data["budgetMinor"]
    reserve = total - spendable(brief.data)
    known = sum(rate for rate in rates if rate is not None)
    if plan:
        known += sum(expense.amount_minor for expense in plan.expenses)
    remaining = total - reserve - known
    return {
        "currency": "EUR",
        "budgetMinor": total,
        "reserveMinor": reserve,
        "knownCostsMinor": known,
        "remainingMinor": remaining,
        "unknownRates": sum(rate is None for rate in rates),
        "withinKnownBudget": remaining >= 0,
    }


def enforce_budget(
    brief: BriefRevision | None, items: Sequence[ShortlistItem], plan: Allocation | None
) -> None:
    """Check all category ceilings and the overall release limit inside a locked write."""
    rates = [package_cost(item) for item in items if item.included]
    budget = budget_for(brief, rates, plan)
    if budget is None:
        return
    if not budget["withinKnownBudget"]:
        invalid("Known costs and the reserve exceed the budget.")
    if plan:
        limits = plan.limits(budget["budgetMinor"] - budget["reserveMinor"])
        limits["creators"] -= sum(rate for rate in rates if rate is not None)
        for expense in plan.expenses:
            limits[expense.category] -= expense.amount_minor
        for category, remaining in limits.items():
            if remaining < 0:
                invalid(f"Costs exceed the {category} allocation. Adjust the split in Budget.")
