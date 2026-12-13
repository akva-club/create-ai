# Find creators and manage credits

Start from a saved brief. In **Creators**, enter up to four distinct
comma-separated video topics within 200 characters. Specific formats such
as “late night piano covers” make it easier to judge why a creator appeared.
Asking for topic suggestions calls the text model. The paid TikTok search
starts separately.

## Choose a shortlist

1. Set the activity and reach filters. The [defaults](../backend/core/creators/selection.py)
   require a post in the last 14 days, three posts in 30 days, 1,000 followers,
   median views of 500 and median engagement of 2%. An unknown value cannot
   satisfy an enabled minimum.
2. Run standard or expanded search. The server finds recent videos, merges
   duplicate authors and checks profiles and recent posts within the credit
   limit. Review the matching post, recent clips and exclusion reasons.
   A partial search may have useful matches even if one page failed.
3. Check audience locations separately if they matter to the campaign.
   The report is a partial provider estimate. An omitted country has an
   unknown share. The search score alone says nothing about audience location.
4. Save up to three creators. Enter quotes and package terms in [Budget](budget.md).
   Removing and adding someone again creates a fresh entry with an unknown
   rate. A committed or paid package must be updated before removal.
5. Review and save the invitation for the selected recipient. The app keeps
   revisions for that project. You choose how to send it.

The [content score](../backend/core/creators/scoring.py) uses the newest
ten distinct posts within 30 days. Topic fit contributes up to 35 points,
active weeks 20, median views 15, median engagement 15, consistency 10 and
a public contact cue 5. Check the sample size and missing metrics before
comparing scores.

## What spends credits

The table shows [ScrapeCreators estimates](../backend/core/integrations/scrapecreators/requests.py).
Model charges, GPU time and the artist's campaign budget are separate.

| Action | Provider credits |
| --- | ---: |
| View saved results, estimate research cost, generate from saved data or use Chromium | 0 |
| Inspect a new TikTok source or account chat reference | 1 |
| Search creators, standard or expanded | Up to 12 or 24 |
| Refresh one creator's profile and videos | Up to 2 |
| Buy an audience report or request a fresh one | 26 |
| Run [video research](video.md#research-an-idea) | Up to 1 per query, maximum 3 |
| Fetch a [trend sample](marketing.md#tiktok-trends) or refresh one published post | Up to 1 |

A saved audience estimate is reused until an explicit refresh, even after it
is marked stale at 24 hours. Without a saved estimate the first request can
cost 26 credits. Other eligible project lookups use `CACHE_TTL_SECONDS`
(default 300). The same fresh keyword page can serve Marketing and Video.
A cache hit makes no provider call.

## Check available credits

Configure comma-separated `SCRAPECREATORS_API_KEYS` in the private `.env`
and recreate `web`. The first command checks each key's balance with the
provider at zero credits. The second reads only the local ledger.

```sh
docker compose up -d --wait web
docker compose exec -T web python manage.py provider_balance
docker compose exec -T web python manage.py provider_balance --ledger-only
```

`CREDIT_SPEND_LIMIT` defaults to 80 across the deployment. `CREDIT_RESERVE`
keeps 20 credits back by default. Keys with an unknown starting balance need
a successful preflight or a confirmed `PROVIDER_INITIAL_CREDITS` value per
key. The [quota calculation](../backend/core/integrations/scrapecreators/quota.py)
accounts for both known charges and outstanding reservations. A single key
must be able to fund an individual provider call.

`providerQuota` reads the ledger through GraphQL. If the total looks wrong,
compare the operation ID and its `ApiCall` records with provider history.
An `UNKNOWN` outcome can still represent a charge. [Reconcile it](deployment.md#diagnose-a-failure)
before repeating the request.
