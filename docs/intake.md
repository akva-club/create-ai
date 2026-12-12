# From a track URL to a release board

Submit one public track URL to the CSRF-protected `POST /api/intake/draft/` endpoint.
It reads public metadata, then builds the campaign proposal in four steps, one
request and one model call of at most 60 seconds each, so every call fits the
model time limit on a CPU host:

1. `market`: genre, keywords, languages, test markets and region.
2. `idea`: the visual idea, pilot budget and reserve.
3. `launch`: the creators, plan and budget card steps.
4. `content`: the video and marketing card steps.

The first response returns `draft` with the observed `source` and no parts, before
any generation. Send `{"draftToken": draft.token}` to run `draft.next`; each
response returns either the next `draft`, with the finished `parts`, or `result`,
the complete answer described below. The token is signed and expires after an
hour. It carries the source and finished parts, so a failed step is retried with
the same token without reading the link again or repeating finished steps. Every
step sees the same context first and its own instruction last, so the model reuses
the processed prompt. The start date is the day the draft began. A link that is not
a track returns `result` with an ordinary answer. `POST /api/intake/` serves chat
about an existing release and links that are not tracks; it refuses a new track.
The finished brief opens with its five cards.
Cards show the brief without a chat. Navigation never starts generation,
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
- For an authenticated track submission, the server saves a project, first brief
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
  references: they are never inspected and never replace the release source. Another
  track requires a new release. At sign-in, importing complete turns with the guest
  token saves the latest proposal without another provider request or generation.
- The release chat applies requested changes, corrections and preferences itself and
  confirms the new values. An ambiguous request gets one clarifying question with two
  or three options instead of a guessed edit; a pure question gets short advice and
  leaves the brief unchanged. Replies are English whatever the user's language.
- The model sees the brief with the total in whole euros and the reserve in percent,
  and today's date. Its edits use the same units, add or remove single keywords,
  languages and countries instead of replacing the lists, and may rewrite any named
  card recommendation. The server converts the edit, applies it to the current brief
  and validates the complete result before storing a revision.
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
| Full TikTok video or music URL | ScrapeCreators sound metadata, including sound ID and clip duration when available |
| Full TikTok profile URL | Creator profile analysis only |

A channel, uploader or sound owner can differ from the performer. Intake never
claims to have listened to the recording. Unsupported URLs and short redirects
fail explicitly. Public music lookups use fixed HTTPS metadata endpoints with a
10-second timeout, a 1 MiB response limit and no redirects. They do not use Chromium.
A user can launch separate Chromium research in the Marketing card.

## TikTok configuration and credits

A new TikTok lookup requires authentication and explicit `allowPaidSources: true`.
The priced submit button authorizes up to one ScrapeCreators credit for that
inspection. The provider credit ledger governs the request. A follow-up about a
saved release does not inspect the track again.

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
