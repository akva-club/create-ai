# Promote a release

Use **Marketing** to test a message, find places to share it and compare
outbound clicks. The workspace belongs to the current brief. A new brief
starts its own marketing plan and results history. Published listening
pages stay active until someone disables them.

## Choose a promotion plan

**Create promotion plan** makes one structured request for the current brief. The timeout
is 60 seconds. Ollama requests up to 850 tokens. Claude adds a 12,000-token
reasoning allowance to that budget and sends a combined limit of 12,850 tokens.
The [prompt](../backend/core/marketing/strategy.py) includes selected brief
fields, a proposed channel test, available funding categories and excerpts
from saved TikTok posts. It excludes chat logs, page bodies, contact lists,
creator rates and raw provider responses.

Compare the two suggested audiences under **Who to reach**. Review the
opening line, channel and reason each group might care. Use the organic
test, paid variant and decision rule to decide what to try first.
**Update plan with trends** appears when new usable excerpts change the
inputs. The current plan stays available if the update fails.

## Find places to share

1. Open **Where to share**, select a channel and a market, and review the
   query or paste a direct HTTPS URL.
2. Select **Find opportunities**. The [Chromium worker](architecture.md#browser-research)
   checks up to three candidate URLs in an automatic search. It uses no
   ScrapeCreators credits. If a site blocks the search, inspect the public
   destination in your own browser or provide another public source.
3. Review the source page before using any address or fee. The ranking gives
   up to two points for matching terms, one for contact or submission text
   and one for a visible email. A high score cannot confirm eligibility.
4. Save the placement with its stage, confirmed fee, notes and pitch.
   A blank fee is unknown. A zero fee means free. Send the pitch yourself.

**Captions and pitches** lets you edit six types of copy. Copy your edits
before leaving the tab. **Restore original** resets the selected format.
Use **Save placement** to keep an outlet-specific pitch with its source.

## TikTok trends

Each submitted search costs up to one [provider credit](creators.md).
Browsing a saved sample and filtering hashtags are free.

| Mode | What the sample means |
| --- | --- |
| By topic | Most-liked results for a keyword or hashtag within the last 7 or 30 days. Posts without a usable date are excluded. |
| Trending feed | One page in provider order. The selected country sets the proxy location. Posts can be from any place or date. |

Each sample holds up to 30 posts. Hashtag counts describe that sample.
They cannot establish growth over time. Open a tile to play the post, or
follow its TikTok link if the embedded player is unavailable.

Strategy, [content plans](campaign-integration.md) and [video ideas](video.md)
can reuse up to three distinct captions per source. Contact details are
redacted, and excerpts are capped at 160 UTF-8 bytes. The model may adapt
an opening or format. Research citations still require the saved evidence
for that particular run.

## Publish and measure a listening link

For a music project, open **Captions and pitches**, choose a channel and
supply up to five track URLs, one per service. **Publish smart link** creates
a public page at `/api/marketing/listen/{pageId}/` showing the artist, title
and listening options. Create a separate page per channel to compare clicks.

Each destination counts outbound requests, including repeat visits and bots.
A click does not prove a stream or a unique listener. Disabling a page also
disables its redirects, including pages created on previous briefs.

## Workspace API

`GET /api/marketing/{projectId}/{briefId}/` returns the workspace. Add
`?watch={jobId}` for one owned search's status. Send a CSRF-protected POST
with a [typed action](../contracts/types/marketing.ts) to change it.

| Action | Effect |
| --- | --- |
| `generate` | Create or reuse a strategy for this brief |
| `discover` | Start a search with a retry key |
| `trends` | Save a topic or feed sample |
| `placement` | Save outreach details for a captured page |
| `result` | Replace daily observations for a channel and date through the API |
| `publish` or `disable` | Create a public page with a retry key or revoke an existing page |

Reuse a retry key only for the same submission. A failed trend request leaves
the previous sample available. A damaged saved page sets `trendWarning` and
is excluded from generation.
