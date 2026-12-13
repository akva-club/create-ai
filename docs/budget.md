# Campaign budget

Open Budget from a project. Use the **My budget**, **Creator fees**, **Compare options**
and **Expenses** buttons to switch views without losing draft changes.
Guests can try a temporary allocation, spending schedule
and ad simulation. An account with a saved release can compare shortlisted creators,
request a model recommendation and apply the draft. Leaving the page discards
unapplied changes. Reset restores the last saved budget.

## Plan a release

New link briefs include an estimate and its rationale. The model proposes sponsored
posts per market, a cap per post, production and Spark Ads spending, and a reserve.
It considers audience or artist evidence, campaign constraints and how much demand remains
uncertain. The server multiplies the post cap by posts per market and the number
of distinct test countries, then adds production and advertising once. It rounds
the gross total up to the nearest cent that covers those costs after reserve.
These are planning caps. Creator quotes and actual expenses remain separate.

The initial sliders approximate those caps in whole percentage points, rounding
the creator share up. Saved allocations take precedence. Changing the total,
reserve or test countries clears the original estimate on the new revision.

Set the total in EUR and the reserve percentage. The reserve rounds up to the next
cent when necessary. **My budget** always shows **Compare spending options** and
**Budget advisor**. With no funds left after the reserve, the cards show percentages.
When funds remain, the cards show euro amounts and the allocation sliders appear.
Each strategy is a starting point for planning, with no assumed market prices.

| Strategy | Creators | Spark Ads | Production | Promo pages |
| --- | ---: | ---: | ---: | ---: |
| Organic first | 65% | 0% | 35% | 0% |
| Balanced | 50% | 20% | 20% | 10% |
| Paid push | 25% | 60% | 10% | 5% |

Without an estimate, up to €100 after reserve favors organic posts. A release
with existing prices starts with enough creator allocation to keep those packages.
Moving one slider redistributes the balance across the others. The app rounds
cumulative category boundaries down to cents, so their differences add up exactly.

Ask AI about saved brief uses the configured generation provider for one suggestion.
It considers the saved brief, total, reserve and shortlist prices. Preview suggestion
loads the recommended split into the draft. Calculation, selection, simulations and
saving require no model call or creator search.

## Compare offers and track expenses

Each shortlisted creator has a price for the whole package of 1–100 videos, an
optional quote, deadline, inclusion choice and payment status. The agreed price
takes priority over the quote. A blank price with no quote is unknown. A zero price
is free. Unpriced packages appear in the warning and do not reduce the balance.
Excluded packages stay available for comparison. Committed and paid packages
require an agreed rate and stay selected during optimization. Update their status
before removing them from the shortlist.

The optimizer compares subsets of the current shortlist within the creator cap.
Reach maximizes total median views across posts. Content fit maximizes the sum of
saved content scores. Audience fit compares mean reported audience shares for
target countries using existing provider estimates. Missing countries do not
establish a zero share. Value maximizes projected views per euro. Offers without
prices or relevant evidence are skipped. The small-account filter requires a known
follower count below 100,000 for new selections.

Use Expenses for up to 50 additional items across ads, production and promo pages.
Every included, priced package and every expense counts exactly once against its
category and the total regardless of payment status. Remaining is the balance after
reserve and these entries. The seven-day schedule places explicitly dated costs
first and distributes the remaining allocations across release stages. The schedule
is a proposal. Payments, ad purchases and messages are never initiated here.
Marketing performance reports are separate observations. Avoid recording a cost
twice in the ledger.

## Understand simulations

The slider compares affordable creator combinations at the selected total. Use this
selection in draft changes inclusion for the preview. Creator scenarios use the
newest matching evidence on the current brief. They sum per-creator view quartiles
or medians multiplied by each package's video count. Quartiles interpolate between
sorted observations and require three or more video counters per creator. A missing
input leaves the corresponding combined estimate blank. Engagements apply each
creator's median engagement rate. Creator CPM uses package fees per thousand views.

Sound uses and streams require user-supplied conversion percentages. Paid impressions
use a separate CPM assumption and the full ad allocation. These are exploratory
scenarios. A viewer may see more than one post.

## Apply a draft

Save budget saves the entire split, expenses, assumptions and packages in
one transaction. The board updates all five cards' workspaces. Future content plans
use included matches from the chosen search. New marketing strategies receive
the funded categories. Existing generated work stays intact.

Changing the total or reserve creates a new brief version. Earlier searches and
generated plans stay in history. New assignments require search evidence from the
current brief. Changes limited to allocation, packages, expenses or assumptions
preserve the brief version. Other brief edits carry the split and ledger forward
and must still fit the limits. Concurrent edits return STALE_BUDGET and require a
fresh project read before applying new changes.
