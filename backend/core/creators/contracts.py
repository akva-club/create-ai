"""Integer monetary values shared by validation and public serialization."""

from typing import TypedDict


class BudgetData(TypedDict):
    currency: str
    budgetMinor: int
    reserveMinor: int
    knownCostsMinor: int
    remainingMinor: int
    unknownRates: int
    withinKnownBudget: bool
