# Content plans

The current release brief is sufficient to plan solo videos. A plan uses the
creative direction, proposed sequence, opening shot, channel test, genre,
keywords, languages, markets and saved start date. An author may choose a new
start date for this calendar without changing the release brief.

## Planning controls

The first plan opens with all settings visible. For a saved plan, open
**Create another plan** to choose a goal, format and schedule. The button
shows the post count for the selected duration and weekly frequency.
Changing a setting does not start generation.

| Preference | Choices |
| --- | --- |
| Goal | Discovery, Community, Followers, Release, Conversion |
| Stage | Starting out, Growing, Launching |
| Format | Flexible, On camera, Faceless, Voiceover, Animation |
| Capacity | 1–7 posts per week, 5–240 minutes per video, up to 300 characters of equipment and constraints |
| Period | 7, 14 or 30 days from the selected date |

The default is three videos per week with a thirty-minute production allowance
per video. The server spreads posts throughout each week and stops at the end of
the requested period. Goal-specific directions include storytelling, community
prompts, participation, experiments, series and behind-the-scenes footage.
The rest of the calendar is open. Each post has a title, two original hooks,
three shots, caption, call to action, hypothesis and target metric.

## Inputs and provenance

- A saved marketing strategy for the current brief contributes positioning,
  organic creative ideas, participation and conversion tests. The applied
  budget contributes funded categories. Numeric prices stay outside the prompt.
- [Saved TikTok trends](marketing.md#tiktok-trends) contribute redacted caption
  excerpts from this brief. New plans freeze these examples for subsequent
  batches. An explicit single-post rewrite reads the latest examples for the same
  brief. These excerpts are creative context and carry no citation IDs.
- Authors may select a current video research run with validated ideas. Its
  references must belong to the saved sample and have project-owned research
  snapshots. The selected idea ID and supporting evidence travel with each post.
- A saved creator search adds reference material. The UI leaves collaborations
  off until requested. API calls that supply a search and omit preferences
  permit collaborations. Only matches with included shortlist packages qualify.
  At most one collaboration is scheduled per week, using each selected creator
  at most once. The first recipient gets a draft invitation. Nothing is sent.
- Source text is untrusted. Validation rejects unsupported claims, repeated
  openings, copied source hooks, unselected citations and invalid invitations.
  Dates, assignments and counter values stay under application control.

## Generation and updates

Each explicit generation request holds the project operation lock and invokes
the configured generator once, outside database transactions, with a 60-second
timeout. The opening batch includes strategy and optional invitation. Each batch
adds up to three posts. The UI requests subsequent batches sequentially for the
selected period. If interrupted after a successful batch, **Continue plan**
resumes the saved draft. A failed opening batch has no result. Failed updates
leave the previously saved plan intact. The UI does not retry failed calls.

Each new plan is a separate version. When more than one exists, dated buttons
in **Plan history** switch between them. **Plan details** shows the selected
version's date range, posting target, strategy, production settings and sources.
**Planning assumptions** lists the saved notes below the calendar.

Edits within a plan use revision checks.
Authors can edit the script, move a post to an open day, swap dates with another
editable post, or lock its content and date. Saving an unlocked state is required
before editing locked content. Rewriting a post resets it to Idea. The other
posts keep their dates, content and status.

Available statuses are Idea, Planned, Recorded and Published. Marking a post
Published records its status only. The app does not upload media. A published
script and its date are fixed. An author may attach a full TikTok video URL at
publication or later. A saved published URL cannot be replaced. Older calendars
and plans for past briefs are read-only.

## Generate scenes from a post

Select an unpublished post in a completed plan for the current brief and click
**Start generation**. The video model uses the saved opening, shots, caption
and call to action. The post stays unchanged. A template request can take up to
90 seconds. Once queued, scene generation requires a connected video worker.

**View progress** or the panel above **Credits** opens the selected batch in
**Video → Scenes**. The panel counts finished scenes while you work in other
projects. A success notification appears once all three clips are ready and
the status changes to **Completed**. If generation fails, review the failed
scene in Video and retry it there. Choose the soundtrack and **Create MP4**
when ready to export.

## Published results

Saving a link costs no credits. Each explicit results refresh uses the existing
ScrapeCreators video endpoint with an estimated cost of one credit. The provider
ledger records attempts. The response must match the linked handle and video ID,
with a valid publication time and view count. Unknown reactions remain null.
The plan stores the latest observation per linked post.

For a new plan, refresh or rewrite, the service considers up to twelve recent
completed plans in this project. It excludes collaborations, repeated video IDs
and videos less than an hour old. It groups observations by handle and completed
hours since publication. A comparison needs two distinct videos and a unique
leader. The largest eligible group supplies the example. Community uses comments
per view, other goals use public views as a creative signal. New follows, sound
uses and link clicks need separate analytics. The comparison suggests a variation
to test and does not establish cause. Rewriting a future post or starting another
calendar requires an explicit action.

## Verification

Run the following checks after rebuilding the application image.

```bash
docker compose exec -T web python manage.py test backend.core.tests.test_campaign backend.core.tests.test_content_plan backend.core.tests.test_ollama --noinput
npm --prefix frontend run check:summary
npm --prefix frontend run build
```

The backend tests use isolated PostgreSQL data with controlled provider and
model responses. They do not consume credits.
