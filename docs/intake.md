# Home input: task analysis and source inspection

The home input sends text to `POST /api/intake/`. The backend recognizes an explicit
supported URL, reads source metadata, and passes the observed facts and user task to
the configured local Ollama model. Plain text goes directly to task analysis. The
response includes the actual model name, a bounded English answer, task category,
and the source facts available to the model. There is no scripted model reply.

## Contract

```json
{
  "messages": [
    { "role": "user", "content": "Help me plan a creator campaign for my new single." }
  ]
}
```

The request must alternate `user` and `assistant`, start and end with `user`, and
contain at most 15 messages and 8000 characters total. Each message contains 1-2000
characters. Only one explicit URL is inspected per request. System messages, model
selection, arbitrary metadata endpoints, and unknown input fields are rejected.

Successful responses contain `task` (`release_planning`, `creator_analysis`, or
`clarification`), `reply`, `model`, and `source`. Source fields use camelCase and
are declared in `contracts/types/intake.ts`. Missing fields remain null and are
listed in `missingFields`; the model must not fill them with guesses. Source data
is not evidence that the audio was listened to or a requested campaign was executed.

All requests require CSRF. Task analysis is public and does not create accounts,
projects, briefs, creators, or project snapshots. Existing project and upload
operations still require authentication and ownership. A track becomes release
input only after an explicit `Use this track` action and subsequent confirmation.
Local files retain their existing attachment and validation flow.

## Source support

| Source | Available inspection |
| --- | --- |
| Full Spotify track URL | Public oEmbed title and artwork; author only when provided |
| Full YouTube video URL | Public oEmbed title, channel/author, and thumbnail |
| Apple Music song or album URL with track ID | iTunes title, artist, artwork, album, genre, duration and release date when returned |
| Full SoundCloud track URL | Public oEmbed title, author and artwork when returned |
| Full TikTok profile URL | ScrapeCreators provider ID, handle, display name, bio and follower count |

A channel/author value is a source hint, not artist confirmation. Genre, audience,
lyrics, tempo, and listening results are not inferred from a URL. Short links,
TikTok video/sound URLs, arbitrary websites, and unsupported music services return
`UNSUPPORTED_SOURCE`. Private or unreachable metadata endpoints fail explicitly.

The backend calls fixed HTTPS metadata endpoints, refuses redirects, imposes a
10-second source timeout and a 1 MiB response limit, and excludes embed HTML. The
browser no longer performs a second automatic metadata fetch while typing.

## TikTok configuration and credits

TikTok profile inspection reuses `AccountedCaller`, `ScrapeCreatorsClient`,
`ResponseParser`, and `CreditLedger`. It makes one profile request through the same
credit accounting used by project operations. It does not create an empty project
to inspect a source and does not purchase audience estimates or paginate videos.
The project snapshot cache remains project-scoped; standalone intake inspections
are not mislabeled as cached snapshots.

The source is the link in the latest user message that contains one, so a clarifying
answer without a link keeps the earlier source. A guest conversation inspects it again
on every turn: a track link stays free, and a TikTok profile costs one credit per turn.
An account conversation reads each link once and reuses the stored observation.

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

Each turn the model receives the recent turns, at most seven messages and 6000
characters, starting with a user message. It also gets the current source and a
memory block. Memory holds the kept facts, the links already read and the questions
already asked, so the model neither asks for a known fact again nor repeats a
question. The model and source calls run outside any transaction. The turn is stored
only if no other turn was stored meanwhile; otherwise the request fails with
`CONVERSATION_CHANGED` and the browser reloads the conversation before a retry.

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
model keeps the facts in memory and does not ask for them again. Both chats show the
kept facts, which the user can edit, add or remove. The saved brief remains the only
input to search and campaigns. Conversations do not train or change the model.

## Model and browser behavior

Ollama uses `OLLAMA_BASE_URL` and `OLLAMA_MODEL`; the local configured model is
`qwen3:4b`. The transport is shared with campaign generation. It uses structured
output, a 12288-token context window, at most 900 generated tokens, and a 60-second
model timeout. The browser request timeout is 90 seconds to accommodate source I/O.
The instructions include the `CopyRules` plain-text instruction, which names the
placeholder words validation rejects. The reply may quote the observed source title,
artist, album or handle verbatim, whole or in part, even when they are not English;
validation ignores those values. Any other non-English text or a placeholder fails
with `LLM_UNAVAILABLE`.

The input disables duplicate submissions while waiting. Errors retain the typed
message for an intentional retry. Confirmed turn pairs and observed source data
are saved in the current guest or account draft. A new release keeps a stored
conversation in the history and clears a guest draft; changing account cancels the
browser request and restores that account's separate draft. Model content is rendered as text, never
as HTML.

Regression tests use isolated collaborators and provider fixtures. Live acceptance
must use the running Docker API and real configured services. A passing fixture
parser is not evidence that TikTok credentials or upstream schemas work live.
