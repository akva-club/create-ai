# From a link to a promotion board

Submit one supported public URL to the CSRF-protected `POST /api/intake/draft/` endpoint.
The server reads the metadata once. It determines the subject before artist
research, generation or project creation. Each draft and brief records its
`promotion`. The source kind identifies a recording, video or TikTok profile.

| Promotion | Signals | Focus |
| --- | --- | --- |
| `track` | Music links, official clips, music channels or a song announcement | Listening, saves and sound use |
| `blog` | Vlogs, personal series and creator profiles | Repeatable posts, comments and follows |
| `news` | News channels, reporting and bulletin cues | Dated sources, verification and follow-up coverage |
| `education` | Tutorials and lessons | Demonstrations, saves and the next lesson |
| `other` | Product demos, gameplay, podcasts and other selected topics | A concrete benefit and relevant viewer action |

Video routing uses English cues in public titles, captions, channel names and bios.
A backing track alone cannot determine a video's purpose. A TikTok video brief
uses the caption and handle, excluding unrelated audio credits. A song brief
uses the recording metadata. A missing TikTok sound title rules out song selection.

If `draft.promotion` is null, ask the user what they want to promote. Continue with
`{"draftToken": "...", "promotion": "blog"}` using one of the values above.
Only undecided drafts accept this choice. It reuses the inspected data.
The selected subject stays with the signed draft, guest receipt, saved revisions
and follow-up chat. Existing music briefs retain the track interpretation.
For other subjects the shared `genre` field holds the topic.

## Draft generation

Four generation requests follow, each with a single model call of at most 60 seconds.

1. `market`: genre, keywords, languages, test markets and region.
2. `idea`: the creative concept, cost assumptions, rationale, calculated budget and reserve.
   The budget rationale can use 12 to 1,200 characters. The first post and each
   card instruction remain limited to 400 characters.
3. `launch`: the creators, plan and budget card steps.
4. `content`: the video and marketing card steps.

The first response returns `draft` with the observed `source` and no parts, before
any generation. Send `{"draftToken": draft.token}` to check active research or run
the next generation step once the format is known and `draft.research` is null. Each
response returns either the next `draft`, with the finished `parts`, or `result`,
the complete answer described below. The token is signed and expires after an
hour. It carries the source and finished parts, so a failed step is retried with
the same token without reading the link again or repeating finished steps. Every
step sees the same context first and its own instruction last, so the model reuses
the processed prompt. The start date is the day the draft began. `POST /api/intake/` serves chat
about an existing project, plain messages and standalone profile analysis.
The finished brief opens with its first post, budget and five cards. Open
**Estimated budget** for costs and **Plan and sources** for recommendations and evidence.
After the first follow-up message, **Pinned brief** stays above the conversation.
Select it to expand or collapse the brief. Returning to the message field collapses it.
Navigation never starts generation,
creator outreach, publishing, research or spending.

```json
{
  "messages": [
    { "role": "user", "content": "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT" }
  ]
}
```

The request holds up to 15 alternating user and assistant messages, starting and
ending with the user, at most 2000 characters each and 8000 total. The latest user
message containing a URL selects a single source. Plain text and profile analysis
can return an attributed answer without a release.

## Artist research

Submitting a track as an account starts sandboxed Chromium. The right pane shows
the actual session alongside the chat, with a stacked layout on narrow screens.
Collapse the pane to disconnect the viewer, reopen it to resume watching or expand
it to full screen. Escape returns to the split view. The search continues while
the pane is collapsed. Guests generate from provider metadata only.

The server uses public metadata to build a search query. It never includes private
chat messages. When Spotify omits the artist, Chromium first checks the matching
track embed for a credit. The artist search target is a Google search URL.
When a name is available, the worker also checks a direct Wikipedia reference.
For a YouTube video without an artist clue, the search uses the main title
without quoting the entire description. The direct reference is the canonical
video URL. The worker can inspect it even when Google requires verification.
The worker inspects up to three original pages. Browser
results are matched to the recording or artist, with search snippets excluded.
Names from video titles and channel credits remain clues. They cannot establish
a verified performer. Ambiguous names can still match unrelated artists.

While `draft.research` has an empty `code`, use its `jobId` for the
[owned stream](browser-collection.md) and poll with the newest draft token every
two seconds. A Spotify credit lookup may change the job ID. The candidate name
stays out of the brief unless the second search finds matching evidence.

On a worker failure, timeout, cancellation, full queue or lack of matching evidence,
the response includes a diagnostic `code` and `message`. The app keeps the
last research panel and diagnostic visible while the brief continues from the
original provider metadata. The user can collapse the panel at any time. Send
the newest draft token alone or with `researchAction: "skip"` to clear the
diagnostic. An explicit `retry` requests another search instead. **Skip research**
during an active search also requests cancellation. These requests neither repeat
the source lookup nor call a model. Only the original account can continue its
signed draft. Once `draft.research` is null, normal generation resumes.

## Uploaded songs

An account can start a brief from its own WAV or MP3 with `{"uploadId": "..."}`
in place of link messages. The server creates the song's project at once and
queues its transcript on the video worker. The source uses the file's title tag,
or its file name, and its artist and genre tags. A tagged artist is researched as
for a link.

Without an artist tag, the server searches the web for the title. A model reads
the search results and names an artist and title only if it quotes a result that
states both. If nothing matches, the draft returns `waiting: "lyrics"`; poll with
the newest token every three seconds. Once the transcript is ready, the server
searches for the most repeated sung line in quotes and reads those results in the
same way. A recognized song replaces the title, and its artist is researched.
Otherwise a model describes the language, genre, mood and themes of the lyrics in
`source.lyricsSummary`, and the brief is written from that.

`researchAction: "skip"` ends either search or the wait. A failed transcript, or
one not ready after four minutes, also ends the wait. The finished brief is
saved in the upload's project.

The server keeps up to three dated links and excerpts of at most 800 characters
each in `source.artistSources`. All four steps and later discussion receive the
bounded evidence as untrusted context. In the brief, open **Artist research**
to review the sources. A historical chart result alone cannot prove current
demand, audience location or a creator's price.

## Response and chat

`contracts/types/intake.ts` defines the response. `source` holds the dated public
observation. Absent facts stay unknown. `brief` holds the proposed creative angle,
genre or creative direction, keywords, languages, test markets, start date, estimated
budget in EUR cents, reserve in basis points and five recommendations in `actions`.
These are planning estimates. A proposed market does not establish audience geography.
The response also includes the task, English reply and actual model name.

- Guests receive a signed `sourceToken` with the observed source and current proposal.
  Send it with subsequent messages to the same endpoint, optionally with `section`
  set to `creators`, `plan`, `budget`, `video` or `marketing`. Keep the returned token
  after each successful turn. The guest has no server project or revision.
- For an authenticated submission, the server saves a project, first brief
  revision and linked conversation in a single transaction after successful inference.
  It returns `projectId`, `revisionId` and `conversationId` with no token. A performer
  is stored only when confirmed by the source. Manual GraphQL creation still
  requires an artist. Use the project ID to read the saved brief and account tools.
- For account chat, send `content`, current `revisionId` and optional `section` to
  `POST /api/conversations/{id}/messages/`. The conversation's `release` contains
  the current proposal and identities. Questions can leave the revision unchanged.
  An edit appends a validated revision only when values changed. A stale revision
  fails with `STALE_BRIEF`. Reload the conversation before resubmitting.
- A release discussion reuses the verified observation. Links in chat messages are
  references and never replace the release source. In account chat, a message with
  one TikTok video, sound or profile link and `allowPaidSources: true` reads that link
  through ScrapeCreators for one credit; without consent the turn fails with
  `SPEND_CONFIRMATION_REQUIRED` before any lookup. The result is stored on the
  conversation at once, so the same link is never paid for twice, and the model gets
  its caption, sound or bio as `reference`. Other links stay unread, and guests cannot
  pay for a lookup. The chat send button shows the credit when the message has a
  TikTok link. Another
  source requires a new project. At sign-in, importing complete turns with the guest
  token saves the latest proposal without another provider request or generation.
- Each release reply first names its intent: `edit`, `answer` or `clarify`. Only an
  `edit` changes the brief; the model writes the changes before the reply, which
  confirms exactly those values. A question gets short advice and leaves the brief
  unchanged. An ambiguous request gets one clarifying question with two or three
  options instead of a guessed edit. Replies and new values are English whatever the
  user's language.
- The model sees the brief with the total in whole euros and the reserve in percent,
  and today's date. Its edits use the same units, add or remove single keywords,
  languages and countries instead of replacing the lists, and list each rewritten
  card as `{card, text}`. The server converts the edit, applies it to the current brief
  and validates the complete result before storing a revision.
- With an account `section`, the model also receives a read-only, size-limited view of
  that tab: the creator shortlist and latest search matches, the post plan, the video
  research ideas, or the marketing strategy, placements
  and results, with money in euros. It answers from those values. It cannot change
  that data; it names the control on the tab that does, and may change the brief or a
  card instead.
- Every account release turn also receives the budget page: total, reserve, money after
  the reserve, known and creator costs, expenses and the saved allocation. The model
  may return `split`, four whole percentages for creators, Spark Ads, production and
  promo pages that sum to 100. On an `edit` turn the server saves it as a new budget
  allocation that keeps expenses, assumptions and creator packages, and enforces every
  category ceiling; a split below the known costs fails the whole turn with
  `VALIDATION_ERROR`. The browser reloads the project after each account turn.
- Stopping a reply only stops waiting: the server can still store that turn. The
  browser reads the stored conversation before its next message, and after
  `STALE_BRIEF` or `CONVERSATION_CHANGED` it reloads the release before a retry.

## Source support

| Source | Available inspection |
| --- | --- |
| Full Spotify track URL | Public oEmbed title and artwork; author only when provided |
| Full YouTube video URL | Public oEmbed title, channel/author, and thumbnail |
| Apple Music song or album URL with track ID | iTunes title, artist, artwork, album, genre, duration and release date when returned |
| Full SoundCloud track URL | Public oEmbed title, author and artwork when returned |
| Full TikTok video or music URL | Caption and handle for video posts, sound metadata for recordings |
| Full TikTok profile URL | Display name, handle, bio and follower count when available |

A channel, uploader or sound owner can differ from the performer. Intake never
claims to have listened to the recording. Unsupported URLs and short redirects
fail explicitly. Public music lookups use fixed HTTPS metadata endpoints with a
10-second timeout, a 1 MiB response limit and no redirects. Automatic account browser research
runs for tracks after metadata inspection. Marketing research remains independent.

## TikTok configuration and credits

A new TikTok lookup requires authentication and explicit `allowPaidSources: true`.
The priced submit button authorizes up to one ScrapeCreators credit for that
inspection. The provider credit ledger governs the request. A follow-up about a
saved project does not inspect the link again.

Configure `SCRAPECREATORS_API_KEYS` in private `.env`, recreate web, then run the
free balance check before paid requests:

```bash
docker compose up -d --wait web
docker compose exec -T web python manage.py provider_balance
```

`CREDIT_SPEND_LIMIT` and `CREDIT_RESERVE` apply to intake requests too. Missing keys,
unknown balance, exhausted quota, schema changes, and upstream failures remain
explicit errors. They never produce substitute creator data or a successful reply.
No live TikTok verification is claimed until real credentials are configured.

## Account conversations

Signed-in accounts keep conversations on the server. Every route requires a session,
and writes require CSRF. Another account's conversation answers `NOT_FOUND`.

| Route | Purpose |
| --- | --- |
| `GET /api/conversations/` | History: id, title, timestamps and message count, newest first |
| `POST /api/conversations/` | Start one, optionally with complete earlier turns from the browser |
| `GET /api/conversations/{id}/` | Messages, kept facts, observed sources and asked questions |
| `POST /api/conversations/{id}/messages/` | Answer the next user message and store the turn |
| `PUT /api/conversations/{id}/facts/` | Keep exactly the listed facts; omitted facts are removed |
| `DELETE /api/conversations/{id}/` | Delete the conversation and its messages |

The shapes are declared in `contracts/types/intake.ts`. An account holds at most 200
conversations of at most 200 messages each; past either limit the request fails with
`CONVERSATION_LIMIT`. An imported history has at most 40 messages, alternates from
`user` and ends with `assistant`. Imported turns are stored without a model call.

Each turn the model receives the recent turns, at most eleven messages and 8000
characters, starting with a user message. It also gets the current source and a
memory block. Memory holds the kept facts, the links already read, the questions
already asked and up to eight earlier user messages from before the window, each
clipped to 300 characters. The model neither asks for a known fact again nor repeats
a question, and keeps respecting preferences stated earlier. The model and source calls run outside any transaction. The turn is stored
only if no other turn was stored meanwhile; otherwise the request fails with
`CONVERSATION_CHANGED` and the user should reload the conversation before a retry.

Facts are `goal`, `niche`, `region`, `available_time` and `budget`. The model proposes
them with the user's exact words as a quote. The server keeps a proposal only when the
quote appears in a recent user message and the value is English apart from the quote.
Links are kept only as sources the reader observed. Each fact remembers the message
that grounds it. A user edit or removal outranks every earlier message, and only a
later message can replace it. Asked questions are the question sentences of stored
answers; the 12 latest are kept.

After sign-in the browser stores its conversations in the account. Guest chats with a
conversation move into the account, and the account's conversations from other devices
appear in the history. Deleting a chat in the history deletes its stored conversation.
The brief chat of a signed-in account continues the same stored conversation, so the
model keeps the facts in memory and does not ask for them again. Before the brief, the chat lets
the user review, edit, add or remove kept facts. The saved brief remains the only
input to search and campaigns. Conversations do not train or change the model.

## Model and browser behavior

`LLM_PROVIDER` selects `ollama` (default) or `claude`. Claude uses `ANTHROPIC_API_KEY`
and `ANTHROPIC_MODEL` (`claude-haiku-5-5`) with structured output, thinking disabled and
the same timeouts. Ollama uses `OLLAMA_BASE_URL` and `OLLAMA_MODEL`; the local configured model is
`qwen3:4b`. The transport is shared with campaign generation. It uses structured
output and at most 900 generated tokens. Short requests use a 4096-token window.
Larger requests retain the 12288-token window. Each brief step, release chat
answer and task analysis has a 60-second model timeout; the browser allows 80
seconds per request including source I/O.
The Ollama client requests a 20-minute model keep-alive to reduce cold starts.
The instructions include the `CopyRules` plain-text instruction, which names the
placeholder words validation rejects. The reply may quote the observed source title,
artist, album or handle verbatim, whole or in part, even when they are not English;
validation ignores those values. Any other non-English text or a placeholder fails
with `LLM_UNAVAILABLE`.

The input disables duplicate submissions while waiting. Errors retain the typed
message for an intentional retry. Confirmed turn pairs and observed source data
are saved in the current guest or account draft. A new release keeps completed boards in history.
Changing account cancels the browser request and restores the account's own draft. Model content is rendered as text, never
as HTML.

Regression tests use isolated collaborators and provider fixtures. Live acceptance
must use the running Docker API and real configured services. A passing fixture
parser is not evidence that TikTok credentials or upstream schemas work live.
