# Development prompt archive

[How we built GO TO TRENDS](README.md) · [Model prompts inside the product](model-prompts.md) · [Team commits](commits.md)

The first commit used the project name **AKVA CLUB**. It contains three
Ukrainian source documents. The links open those exact versions, including
requirements that later changed. The source excerpts
are English translations. The team brief is shared. It does not record
who typed individual requests into an assistant. The [three practice
prompts](#three-reconstructed-coding-prompts) are labelled separately.
For current instructions, use the [project documentation](../README.md).

| Original file | What it gave the coding assistant |
| --- | --- |
| [Product and team brief](https://github.com/akva-club/create-ai/blob/87b36fda0bf4894d968d1c4e28d00ab5ad4c353a/docs/spec/00-team-contract.md) | A sample artist request, division of work, data model, credit limits and acceptance criteria |
| [Backend prompt](https://github.com/akva-club/create-ai/blob/87b36fda0bf4894d968d1c4e28d00ab5ad4c353a/docs/spec/01-backend-1.md) | The first implementation task, where to stop and what to verify before continuing |
| [API contract](https://github.com/akva-club/create-ai/blob/87b36fda0bf4894d968d1c4e28d00ab5ad4c353a/docs/spec/05-api-contract.md) | HTTP and GraphQL operations, structured model responses, errors and validation rules |

## Give an example and state what it proves

> “A Romanian-language indie pop release. I'm looking for creators for
> Romanian expats in England. Budget €500.” This is the user's intent,
> not verified audience data. Support any other valid track and brief as well.
> Do not hard-code the example into business logic.

[Product brief, line 22](https://github.com/akva-club/create-ai/blob/87b36fda0bf4894d968d1c4e28d00ab5ad4c353a/docs/spec/00-team-contract.md#L22)

The distinction still matters. An artist can choose a market without buying
a creator audience report. A saved report is displayed as a provider estimate.

## Set boundaries for the coding task

> Do not create, edit or rebuild frontend/. Another developer owns the
> frontend from the start.

[Backend prompt, line 5](https://github.com/akva-club/create-ai/blob/87b36fda0bf4894d968d1c4e28d00ab5ad4c353a/docs/spec/01-backend-1.md#L5)

> The current task at this stage ends with the scaffold. STAGE=BLOCKS starts
> as a separate task after the foundation has been handed to the team.
> Do not move on to it automatically.

[Backend prompt, line 9](https://github.com/akva-club/create-ai/blob/87b36fda0bf4894d968d1c4e28d00ab5ad4c353a/docs/spec/01-backend-1.md#L9)

> Implement GET /api/health/ with SELECT 1, returning 200 CONNECTED or 503
> UNAVAILABLE, and /api/graphql/ with a health string. Both checks must work
> independently of an external API or model.

[Backend prompt, line 16](https://github.com/akva-club/create-ai/blob/87b36fda0bf4894d968d1c4e28d00ab5ad4c353a/docs/spec/01-backend-1.md#L16) · [First implementation](https://github.com/akva-club/create-ai/blob/87b36fda0bf4894d968d1c4e28d00ab5ad4c353a/backend/core/views.py#L19-L32) · [Database failure test](https://github.com/akva-club/create-ai/blob/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7/backend/core/tests/test_health.py#L12-L22)

The [initial commit](https://github.com/akva-club/create-ai/commit/87b36fda0bf4894d968d1c4e28d00ab5ad4c353a) contains the database check and a small
schema. A [later commit](https://github.com/akva-club/create-ai/commit/969af7b944355ce36abca4b0091aa90d9290ed4a) introduced the domain API and explicit
generation failures. The original proposal for a substitute template on model
failure was dropped. The app now preserves the last successful draft when
a continuation fails.

## Specify what code must decide

> Do not assign numerical calculations to the model.

[API contract, line 471](https://github.com/akva-club/create-ai/blob/87b36fda0bf4894d968d1c4e28d00ab5ad4c353a/docs/spec/05-api-contract.md#L471)

> Do not allow known costs plus the rounded-up reserve to exceed the budget
> when a rate, shortlist or brief changes. An unknown price must stay
> distinct from zero.

[Backend prompt, line 40](https://github.com/akva-club/create-ai/blob/87b36fda0bf4894d968d1c4e28d00ab5ad4c353a/docs/spec/01-backend-1.md#L40)

The [budget calculation](../../backend/core/creators/budget.py) works in
integer cents. [The budget guide](../budget.md) walks through a €500 example.

## Protect an artist's credits and drafts

> After 24 hours, the saved report has isStale=true, but this does not
> trigger an automatic refresh. A country missing from a partial report
> does not mean 0%.

[Team brief, line 61](https://github.com/akva-club/create-ai/blob/87b36fda0bf4894d968d1c4e28d00ab5ad4c353a/docs/spec/00-team-contract.md#L61).
Andrii's [provider gateway](https://github.com/akva-club/create-ai/commit/2dce840aeb755bda8a9b059cb24e806c57542b72) keeps the last estimate.
The [test advances the clock by 25 hours](https://github.com/akva-club/create-ai/blob/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7/backend/core/tests/test_provider_gateway.py#L398-L413)
and checks that only one paid lookup took place.

> When switching recipients, do not carry over someone else's greeting.
> Saving creates a new DraftRevision. The user can copy it. There is no
> email or direct message delivery.

[Team brief, line 75](https://github.com/akva-club/create-ai/blob/87b36fda0bf4894d968d1c4e28d00ab5ad4c353a/docs/spec/00-team-contract.md#L75).
The [revision test](https://github.com/akva-club/create-ai/blob/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7/backend/core/tests/test_shortlist_history.py#L298-L315)
saves two drafts for one creator and a third for another. It checks the
original text and the recipient of the last draft.

> “Retry LLM · 0 API credits” (regroupIdeas) reads the saved videos,
> creates a new SAVED_DATA run linked to its parent, and keeps the original
> window and source timestamps. No TikTok HTTP requests.

[Team brief, line 135](https://github.com/akva-club/create-ai/blob/87b36fda0bf4894d968d1c4e28d00ab5ad4c353a/docs/spec/00-team-contract.md#L135).
The [research implementation](https://github.com/akva-club/create-ai/commit/55116b2a26686fe4115d8024c265fed850c3d50d) lets an artist try again after
a failed model call. The [test compares provider call counts](https://github.com/akva-club/create-ai/blob/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7/backend/core/tests/test_research_service.py#L292-L312)
before and after generating ideas from the saved sample.

## Make the board work on a phone

> On a narrow screen, the sidebar is compact or slides out, columns stack
> vertically, tabs remain accessible without clipping, and forms, cards
> and MP4s do not cause horizontal overflow.

[Team brief, line 186](https://github.com/akva-club/create-ai/blob/87b36fda0bf4894d968d1c4e28d00ab5ad4c353a/docs/spec/00-team-contract.md#L186).
YuraRR [added swipe navigation](https://github.com/akva-club/create-ai/commit/e5d30addd43941e9363e787e2eb8d3feb5f3b5da) and then
[paused scroll snapping while a card opens](https://github.com/akva-club/create-ai/commit/3fc11689bc648dcb0d497089081579914d8946a2).
The [board geometry check](https://github.com/akva-club/create-ai/blob/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7/frontend/scripts/board.check.ts#L34-L38)
checks full-width content at 390 and 979 pixels. It covers dimensions
only. Gestures and animation still need a device check.

## Separate preview from export

> The local model adapts three short scenes. The hook runs from 0 to 3
> seconds, the development from 3 to 11 and the question from 11 to 15.
> Keep the caption separate.

[Team brief, line 141](https://github.com/akva-club/create-ai/blob/87b36fda0bf4894d968d1c4e28d00ab5ad4c353a/docs/spec/00-team-contract.md#L141).
dxxdimaxxd [added the video studio](https://github.com/akva-club/create-ai/commit/c33af0ad69be408533c3c2d93544b57d22eee1ec) and later
[used the song's lyrics to guide scenes](https://github.com/akva-club/create-ai/commit/0b985851701fbbe9ccc4cbbfdb64b5008309333b).

> Changing the preview does not start a render. Use a separate “Create MP4” button.

[Team brief, line 143](https://github.com/akva-club/create-ai/blob/87b36fda0bf4894d968d1c4e28d00ab5ad4c353a/docs/spec/00-team-contract.md#L143).
The [export button](https://github.com/akva-club/create-ai/blob/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7/frontend/src/videos/Video.tsx#L466-L474)
starts the render. YuraRR's [editor change](https://github.com/akva-club/create-ai/commit/5e32ccc5f6bb726b586580571481b0d351e9884a) lets an artist
open an earlier finished version as well as the latest one.

> Do not loop a short file or pad it with silence.

[Team brief, line 147](https://github.com/akva-club/create-ai/blob/87b36fda0bf4894d968d1c4e28d00ab5ad4c353a/docs/spec/00-team-contract.md#L147).
A [test with too little audio remaining](https://github.com/akva-club/create-ai/blob/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7/backend/core/tests/test_videos.py#L397-L409)
checks that the renderer receives no work and no render record is created.

## Ask for evidence of completion

> Report the commands you ran (Django check, migration check, tests), actual
> results and blockers. Do not declare the entire product ready before
> the second workstream or describe fixtures as live results.

[Backend prompt, line 70](https://github.com/akva-club/create-ai/blob/87b36fda0bf4894d968d1c4e28d00ab5ad4c353a/docs/spec/01-backend-1.md#L70)

The [verification record](../testing.md#hackstage-verification) shows what
ran on this revision and where the checks found discrepancies.

## Three reconstructed coding prompts

These are new exercises based on the linked changes. Each one describes
a task and a way to check the result. The names identify the commit authors.
The wording is reconstructed for this guide.

### Andrii Marchenko · Recover a partial brief

> Split brief generation into market, idea, launch and content calls.
> Save each successful step in a signed draft. Force a timeout during the
> idea step, then retry it. Show that the market is preserved, the track
> link is read once and an altered token is rejected.

[Change](https://github.com/akva-club/create-ai/commit/f735789b5de21e5fe5682db8537ff8b98bb61b90) · [Timeout and token checks](https://github.com/akva-club/create-ai/blob/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7/backend/core/tests/test_track_brief.py#L258-L286)

### YuraRR · Edit clips across two sources

> Split a 20-second clip at second five. Insert seconds two through six
> from a second clip between the halves. Verify the 24-second duration
> and map the playhead at seconds six and nine back to the correct
> source times. Reject a cut too close to an existing edge.

[Change](https://github.com/akva-club/create-ai/commit/cd515b5c1b986df9f8c7b0020115b51f112f98d0) · [Timeline checks](https://github.com/akva-club/create-ai/blob/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7/frontend/scripts/clip.check.ts#L14-L33)

### dxxdimaxxd · Keep budget advice read-only

> Start with a 50% creator share and a €20 cover-art expense. Simulate an
> answer that suggests 70%. Verify that nothing is saved until the user
> asks for an edit. Then try moving everything to ads and prove that the
> existing expense and last valid split survive.

[Change](https://github.com/akva-club/create-ai/commit/957537fefb186eff22d09752b7b1d89cb854f299) · [Allocation checks](https://github.com/akva-club/create-ai/blob/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7/backend/core/tests/test_track_brief.py#L415-L487)

## Other design records

The [Chromium migration proposal](https://github.com/akva-club/create-ai/blob/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7/docs/architecture-migration-plan.md)
and [Google sign-in specification](https://github.com/akva-club/create-ai/blob/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7/docs/frontend-social-auth.md)
are archived at their last reviewed versions. These are engineering plans.
They describe more than the features available in the running product.

## Read the originals offline

A full Git clone contains the original files even after their removal from the
working tree. These commands print them without switching branches.

```sh
git show 87b36fd:docs/spec/00-team-contract.md
git show 87b36fd:docs/spec/01-backend-1.md
git show 87b36fd:docs/spec/05-api-contract.md
```

For the contribution totals and the commands that reproduce them, see
[Verify the counts](commits.md#verify-the-counts).
