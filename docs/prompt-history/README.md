# How we built GO TO TRENDS with AI

**HACKSTAGE · AKVA CLUB** · [Try the app](https://tiktok.akva.club/) · [Project guide](../README.md)

“Which allocation is best?” An artist asks for advice. The model suggests
moving 70% of the budget to creators. Should the app change the saved plan?

That [test case](model-prompts.md#a-question-and-an-edit-have-different-effects)
checks that advice leaves the plan untouched. Artists use the app
to plan releases, find creators and edit videos. We used coding assistants
to build it, then wrote checks for what the models inside it could change.

| Contributor | Follow their work | Commits | With Claude credited |
| --- | --- | ---: | ---: |
| [Andrii Marchenko](commits.md#andrii-marchenko) | Release briefs, creator research, copy checks and campaign posts | 54 | 25 |
| [YuraRR](commits.md#yurarr) | Release board, chat progress, mobile navigation and clip editing | 22 | 21 |
| [dxxdimaxxd](commits.md#dxxdimaxxd) | Chat edits, budget allocation, song identification and video generation | 19 | 19 |

The [commit index](commits.md) covers 95 non-merge commits and 20 merged
pull requests through [`6ab3e1a`](https://github.com/akva-club/create-ai/commit/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7). The last column counts explicit
Git co-author credits. The repository preserves [development instructions](development.md)
and [prompts the app sends to models](model-prompts.md). Personal chat
transcripts are unavailable. The [three reconstructed tasks](development.md#three-reconstructed-coding-prompts)
show how to ask a coding assistant to reproduce each contributor's work.

## What happens when the model times out?

Andrii's [first prompt](https://github.com/akva-club/create-ai/blob/5c6241a4a3a3aad2cb50bf9dbbe7e6deb5a465b6/backend/core/intake/services.py#L92-L110)
asked for an entire release brief in one response. A timeout could lose
the whole proposal. [PR #17](https://github.com/akva-club/create-ai/pull/17)
split the work into four calls. The server signs a record of each completed
step so the artist can resume.

| Step | What the artist gets | If the idea request times out |
| --- | --- | --- |
| Market | Search terms, languages and countries | Kept |
| Idea | First post and cost assumptions | Retry this step |
| Launch | Creator, calendar and budget suggestions | Still to come |
| Content | Video and marketing suggestions | Still to come |

Even a successful step could disappear. [PR #18](https://github.com/akva-club/create-ai/pull/18)
documents a bug where dropping unknown fields made the browser reject the
draft. Andrii [preserved those fields as null](https://github.com/akva-club/create-ai/commit/fe43b8173a9171c71c2ed314d519efbd6bad760c). YuraRR
[put progress and retry in the chat](https://github.com/akva-club/create-ai/commit/23710217b6b096132521bcebd8f4e4f1b311118f). The [retry button](https://github.com/akva-club/create-ai/blob/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7/frontend/src/board/AskBox.tsx#L206-L221)
sends the last draft token. A [forced timeout test](https://github.com/akva-club/create-ai/blob/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7/backend/core/tests/test_track_brief.py#L258-L286)
checks that the market survives and the link is inspected only once.

## When should the app reject a suggestion?

**A caption can be too short to prove copying.** A reference that says
“love” could cause a longer original line to fail the copy check. Andrii
[shared the rules between prompt and validator](https://github.com/akva-club/create-ai/commit/f7c36c393040367b35b018396dcf66dd8b1fddc9) and
[refined the comparison](https://github.com/akva-club/create-ai/commit/9bf5434be271f3cb54b8f61bc631ab9f2e881aa8). Both commits credit Claude.
The [regression cases](https://github.com/akva-club/create-ai/blob/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7/backend/core/tests/test_copy.py#L70-L86)
show exactly where the team drew the line.

| Reference caption | Proposed opening | Copy check |
| --- | --- | --- |
| love | A quiet love song for late walks | Passes |
| love | Love | Rejected |
| Morning routine with coffee and records | morning routine with coffee | Rejected |

**Advice can sound like an edit.** dxxdimaxxd [separated questions from
edits](https://github.com/akva-club/create-ai/commit/faf43a2fa8c82c0b667fb7aadfbc4a97e3347202) and [connected chat to the budget](https://github.com/akva-club/create-ai/commit/957537fefb186eff22d09752b7b1d89cb854f299).
In a [controlled conversation](model-prompts.md#a-question-and-an-edit-have-different-effects),
the artist asks “Which allocation is best?” The simulated model suggests
70% for creators. The saved share stays at 50%. When the artist asks the
app to apply a split, it saves 70% and keeps the €20 production expense.

## How does a saved post become an editable video?

1. **Andrii** [connected a saved calendar post to the generator](https://github.com/akva-club/create-ai/commit/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7).
   The [prompt](https://github.com/akva-club/create-ai/blob/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7/backend/core/videos/templates.py#L244-L258) says
   “Follow its three shots in order, one per scene. Preserve its opening and call to action.”
2. **dxxdimaxxd** built the [GPU worker](https://github.com/akva-club/create-ai/commit/139aadae8cc6169bb32e28b43a97e5654fbdec07) and [revised the shot
   instructions](https://github.com/akva-club/create-ai/commit/e627aab2256127d73f68d6a9ea104017bb385160) to describe movement and timing. A [queue test](https://github.com/akva-club/create-ai/blob/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7/backend/core/tests/test_videos.py#L252-L299)
   checks that a second click cannot queue the same pending batch twice.
3. **YuraRR** added a [clip editor](https://github.com/akva-club/create-ai/commit/cd515b5c1b986df9f8c7b0020115b51f112f98d0) and let the artist
   [open any finished MP4](https://github.com/akva-club/create-ai/commit/5e32ccc5f6bb726b586580571481b0d351e9884a). In the [timeline test](https://github.com/akva-club/create-ai/blob/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7/frontend/scripts/clip.check.ts#L14-L33),
   inserting four seconds from another source into a 20-second clip produces
   a 24-second cut. At second nine, playback returns to second five of the
   original clip.

## Explore the evidence

- Compare the [development prompts](development.md) with the changes and tests that followed.
- Read the [model instructions](model-prompts.md) behind search, chat, song identification and video generation.
- Browse [team commits and pull requests](commits.md) or reproduce the counts.
- See the [verification record](../testing.md#hackstage-verification) for controlled replies, live HTTP checks and an FFmpeg render.

You can follow the examples without spending provider credits or running a model.
