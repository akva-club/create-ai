from collections.abc import Sequence

from backend.core.briefs.models import BriefRevision
from backend.core.common.validation import invalid
from backend.core.creators.contracts import BudgetData


def budget_for(brief: BriefRevision | None, rates: Sequence[int | None]) -> BudgetData | None:
    """Calculate integer costs and reserves while distinguishing unknown rates from zero."""
    if brief is None:
        return None
    total = brief.data["budgetMinor"]
    reserve = (total * brief.data["reserveBps"] + 9999) // 10000
    known = sum(rate for rate in rates if rate is not None)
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


def enforce_budget(brief: BriefRevision | None, rates: Sequence[int | None]) -> None:
    """Reject costs that exceed the brief budget including its reserved amount."""
    budget = budget_for(brief, rates)
    if budget is not None and not budget["withinKnownBudget"]:
        invalid("Known rates and the reserve exceed the budget.")
