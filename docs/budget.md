# Budget a campaign

Open **Budget** to set a total, hold back a reserve and divide the rest among
creators, Spark Ads, production and promotion pages. Guests can try a temporary
split. Sign in to save creator packages, expenses and assumptions.

## Compare the same €500 budget

With a 20% reserve, €100 stays unallocated and €400 is available. The
[presets](../frontend/src/creators/budget/planner.ts) divide those €400.

| Preset | Creators | Spark Ads | Production | Promo pages |
| --- | ---: | ---: | ---: | ---: |
| Organic first | €260 | €0 | €140 | €0 |
| Balanced | €200 | €80 | €80 | €40 |
| Paid push | €100 | €240 | €40 | €20 |

Suppose you choose **Balanced**, include a €150 creator package and record
a €20 production expense. You have €230 left overall, but only €50 more
for creators. A second €60 package would exceed that category by €10.
Adjust the split or exclude a package before saving.

The **Budget advisor** uses the saved brief and known package costs.
Previewing its suggestion changes the draft. **Save budget** applies it.
A direct request in [account chat](intake.md#discuss-or-revise-the-brief)
can also save a split. The same cost limits apply to both paths.

## Where the first estimate comes from

The model proposes a number of sponsored posts per market, a cap per post,
production and advertising costs, plus a reserve percentage. The server
[calculates the total](../backend/core/briefs/proposals.py) from those inputs.

1. Multiply the number of distinct test countries by posts per market and
   the per-post cap. Add production and advertising once.
2. Increase that amount enough to cover the reserve, rounding up to a cent.
3. For an applied budget, round the reserve up to a cent and allocate the
   rest using four whole percentages totaling 100. The server rounds the
   cumulative category boundaries so every cent is accounted for.

These are planning assumptions. Replace them with actual quotes as they arrive.

## Compare offers and track expenses

- Enter a package price covering all 1–100 posts in the offer. An agreed
  rate takes priority over a quote. A blank rate and quote mean unknown.
  A zero price means free.
- An included package counts once. Committed or paid packages must keep
  their agreed rate and stay included. Exclude an uncommitted offer to
  compare alternatives without counting its price.
- **Expenses** accepts up to 50 additional items for ads, production and
  promo pages. Enter each cost once. Payment status tracks progress and
  leaves the cost in the budget.
- Simulations use saved creator statistics and your assumptions for ad
  prices and conversions. Viewers can overlap and missing estimates stay
  unknown. No payment or ad purchase takes place.

## Save and resolve conflicts

`applyBudget` takes the current `budget.version`, one package per shortlisted
creator and the full plan. API amounts are integer EUR cents. Reserve and
conversion rates use basis points, so 20% is `2000`. The [server](../backend/core/creators/planning.py)
writes the plan and packages together.

Changing the total or reserve creates a new brief revision. Editing the
split or expenses alone preserves the current brief. A `STALE_BUDGET` error
means the underlying brief, allocation, shortlist or rates changed. Reload
the project and reconcile the latest amounts before saving.
