# Build a content plan

A saved brief is enough to plan solo posts. Open **Content plan** and
select a goal, start date, format and workload. The calendar can start on
a different date from the brief.

| Control | Choices |
| --- | --- |
| Goal | Discovery, Community, Followers, Release or Conversion |
| Stage | Starting out, Growing or Launching |
| Format | Flexible, On camera, Faceless, Voiceover or Animation |
| Schedule | 7, 14 or 30 days, 1–7 posts per week |
| Production | 5–240 minutes per video, plus equipment and constraints |

The default is three posts in seven days with 30 minutes per post. The
[server](../backend/core/campaigns/planning.py) schedules each post.
The model writes the strategy, opening, shots, caption and call to action.

## Choose optional sources

- To plan a collaboration, select a [creator search](creators.md) for the
  current brief and include the shortlisted package in [Budget](budget.md).
  The calendar assigns at most one collaboration per week and uses each
  selected creator at most once. You can edit the invitation before sending
  it yourself.
- Select a [video research run](video.md#research-an-idea) to use its ideas
  and supporting posts. Search and research must belong to this project
  and brief.
- Saved [TikTok trends](marketing.md#tiktok-trends) can influence scripts.
  A draft keeps the same examples across batches. Rewriting an individual
  post can use newer examples for the same brief.

## Generate and revise

`generateCampaign` starts a new plan. Each batch adds up to three posts.
The frontend requests subsequent batches in sequence. For example, six
posts take two successful calls. If the second fails, **Continue plan**
resumes the saved first batch. A failed opening batch has no result.

In the [API](../contracts/graphql/campaigns.graphql), an incomplete plan is
`DRAFT`. A completed plan has the status `OLLAMA` even when Claude generated
the copy. Read the stored model field for the actual model.

1. Select the version in **Plan history**. Review its assumptions and sources
   in **Plan details**.
2. Move an editable post to an open day, swap dates, edit its script or
   request a rewrite. Unlock a locked post first. A rewrite resets its status
   to **Idea**.
3. To make a video, select an unpublished post in a completed plan for
   the current brief. **Start generation** queues three [video scenes](video.md)
   using the saved script. The post itself stays unchanged.

`continueCampaign` and post updates require the run ID and current result
revision. Post actions also require the stable `scriptId`. Reload after
`STALE_PLAN`. Plans attached to a previous brief are read-only.

## Record published results

**Published** records a status and locks the script and date. Publish on
TikTok separately. You can attach a full TikTok video URL now or later.
A saved published URL cannot be replaced. Saving it is free. An explicit
`refreshCampaignPost` costs up to one [provider credit](creators.md).

The [comparison](../backend/core/campaigns/performance.py) considers up to
12 completed plans and groups distinct solo videos by account and completed
hours since publication. It needs two videos at least an hour old and a
unique leader. Community compares comments per view. Other goals compare
views. A winning opening suggests a variation to test. Follows, sound uses
and conversions need their own measurements.
