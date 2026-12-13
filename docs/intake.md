# From a source to a saved brief

Paste one public link into the start screen. The first preview shows what
GO TO TRENDS could read from the source. If the subject is unclear, choose
**track**, **blog**, **news**, **education** or **other**. A video's background
song does not determine the subject of the campaign.

| Start with | What happens |
| --- | --- |
| Spotify track, Apple Music song or album link with a track ID, SoundCloud track, YouTube video | The server reads public metadata. A guest can generate a brief and discuss it in this browser. |
| Full TikTok video, sound or profile URL | Sign in and confirm the displayed lookup cost. A new inspection uses up to one [provider credit](creators.md). |
| MP3 or WAV up to 20 MiB | Sign in and upload the file. The server checks its content and duration, creates a project and queues transcription. |
| **skip the brief** | Open a card for a quick guide to the missing data and next steps. Choose **Add a link** to return to the input without submitting anything. |

[Source recognition](../backend/core/intake/sources.py) accepts one URL at a
time. Use the original service link if a redirect or short link fails.
An uploader can differ from a performer. A proposed target country is
a market to test, while measured audience locations need a separate report.

## Artist research

For a signed-in track submission, [Chromium](architecture.md#browser-research)
looks for public evidence about the artist. Open **Artist research** to review
the sources. Collapsing the viewer keeps the search running. If a source is
blocked or ambiguous, the brief can continue from the available metadata.
Use **Skip research** to end a search or wait.

For an upload without an artist tag, the app first searches the title. If
that is inconclusive, it can wait up to four minutes for a transcript and
search a repeated line. If the track remains unidentified, a lyrics summary
can inform the proposal. This is an inference about the song, separate from
verified artist metadata.

## How a draft advances

`POST /api/intake/draft/` accepts one of `messages`, `uploadId` or
`draftToken`. A TikTok lookup additionally requires `allowPaidSources: true`.
All browser submissions require CSRF protection. A first request for a
public track can use this JSON body.

```json
{
  "messages": [
    {"role": "user", "content": "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT"}
  ]
}
```

1. Keep the latest `draft.token` and send it back as `draftToken`. Only an
   undecided draft accepts a `promotion` choice. A signed token expires
   after one hour.
2. While `draft.research` is active or `waiting` is `lyrics`, poll with the
   latest token. An explicit `researchAction` can skip research or retry a
   failed search.
3. Each generation request completes one step. `market` selects test
   markets, `idea` proposes a post and cost assumptions, `launch` fills the
   creator, plan and budget cards, and `content` fills video and marketing.
   If a step fails, retry with the last successful token. This reuses the
   inspected source and completed steps.
4. A finished `result` contains the proposed brief. A guest keeps a signed
   `sourceToken`. A signed-in user receives `projectId`, `revisionId` and
   `conversationId`. Signing in can import completed guest turns with the
   latest proposal without another lookup.

[Draft implementation](../backend/core/intake/drafts.py) ·
[Request and response types](../contracts/types/intake.ts)

## Discuss or revise the brief

Compare “What would a €500 budget cover?” with “Set my budget to €500 and
keep 20% in reserve.” The first asks for advice. The second asks for an edit.
The model returns an intent of `answer`, `clarify` or `edit`. The server
validates edits and saves a changed brief as a new revision. A [budget split](budget.md)
can also be saved separately on an account project.

The current tab provides context for questions. Edit rates, calendar posts
and placements in their own tools. A single TikTok link in account chat can
be inspected as a reference with consent. The conversation keeps the latest
five reference lookups for reuse. A reference leaves the original source intact.

| Route | Use |
| --- | --- |
| `POST /api/intake/` | Guest follow-up with messages and the latest source token, or standalone task analysis |
| `GET` or `POST /api/conversations/` | Read account history or create a conversation, optionally importing up to 40 messages in complete turns |
| `GET` or `DELETE /api/conversations/{id}/` | Read a conversation or delete it with its messages |
| `POST /api/conversations/{id}/messages/` | Send `content`, current `revisionId` for a release and optional `section` |
| `PUT /api/conversations/{id}/facts/` | Replace the set of kept facts. Omitted facts are removed. |

Stopping a response in the browser can leave a completed turn on the server.
Reload the conversation before repeating a request after an interruption,
`STALE_BRIEF` or `CONVERSATION_CHANGED`.
