# Campaign marketing

Marketing opens on **Promotion plan**. The buttons at the top switch between
the plan, audience ideas, places to share, TikTok trends and copy.
Guests see their existing brief recommendation. Account holders can explore
public pages, generate a strategy, save drafts and publish listening links.

## Costs and evidence

Music projects include listening links and music outlets.
Other campaigns use topic-specific searches and pitches.

**Create promotion plan** makes one structured request for the current brief. It requests
at most 850 output tokens from the configured Ollama or Claude client with a
60-second timeout. The prompt contains bounded release fields, the proposed
channel test, budget availability, funded categories and relevant examples from
the current brief’s saved TikTok pages. Chat logs, page bodies, URLs,
contact lists, rates and raw provider payloads stay out of the prompt.

The project operation lock prevents overlapping generations. Successful copy is
stored after an ownership and revision check. When new usable TikTok excerpts
change the model input, the promotion plan offers **Update plan with trends**
and the workspace sets `plan.canUpdateFromTrends`. The user must request the
update. An unchanged set of excerpts or no usable posts reuses the saved plan.
A failed update preserves the existing plan. There is no automatic model retry.
The strategy covers launch stages, geography, participation, organic and paid
experiments, a decision rule, two audience hypotheses and reusable English
promotion copy. A placement draft combines this copy with the inspected domain,
matching terms and a channel-specific request. Only saved placement edits persist.

**Captions and pitches** offers six copy formats. Switching formats keeps each
local edit until the user leaves this tab. **Restore original** resets only the
selected format. Copy the text before leaving to keep changes.
The application never sends drafts or purchases ads.

In **Where to share**, pick a channel tag and a flag from the brief, or choose
**Global**. Review the suggested query or paste a direct HTTPS link, then select
**Find opportunities**. The [Chromium worker](browser-collection.md) uses
no model calls or ScrapeCreators credits.
Automatic searches inspect at most three candidate URLs on the initial pass.
The session deadline, recovery rules, navigation limit and egress checks still
apply. When a search or page needs verification, select **Open search in your
browser** or **Open page in your browser** to visit it independently. Copy the
HTTPS address of a public source, then use **Edit query or paste a link** and
select **Find opportunities**. Manual sessions accept a new link or query
directly through **Guide agent**. A completed session stays visible until you
hide the panel. **View Chromium research** reopens saved captures.

**Search results** opens below the form and updates when the search finishes.
Use **View results** in the notification to return to the search, **Earlier
searches** to review another query or **All pages** to filter across searches.
Each search carries its original retry UUID in `requestKey`, its public
destination in `url`, the job error code in `code` (empty without a failure)
and the review cards for its original URLs in `captureIds`.
Repeated URLs share one card so an existing placement stays attached.

Only readable original captures appear as candidates. Each matching brief term
adds one point, up to two points. A submission or contact cue and a visible
email each add one point. These four signals order pages for human review.
Pages with no matching signals keep the excerpt under **Show page excerpt**.
The first visible address may be unrelated to submissions. Fee excerpts are
unverified. A saved fee is user-confirmed in integer EUR cents. Null means
unknown and zero means free. Compare tactics on similar-artist and trend pages
using the quoted source excerpts.

## Who to reach

The audience cards show the plan’s suggested groups, channels and motivations.
Use **Copy** to copy an opening line. **Creator audiences** shows country
estimates for creators matched to the current brief when available.

**Saved TikTok videos** keeps topic and feed results separate from the latest
nonempty Video and Creators samples for this brief. Video and Creators show
distinct posts by view count. Select a hashtag to filter that sample, then
open a tile to play a post and step through the filtered videos. **All** clears
the filter. Hashtag counts describe only the selected sample.

## TikTok trends

Open **TikTok trends** from Marketing, the Trends channel in Opportunities or
**Saved TikTok videos** in Who to reach. The Video and Creators buttons open the
corresponding page of the same release. Navigation and workspace reads never
start a paid request.

- **By topic** sends a user-editable keyword or hashtag, a 7 or 30 day window
  and the most-liked sort to [ScrapeCreators keyword search](https://docs.scrapecreators.com/v1/tiktok/search/keyword/).
  The first suggestion comes from the genre or a brief keyword. Results exclude
  missing dates and posts outside the exact window at retrieval time.
- **Trending feed** requests one [TikTok feed](https://docs.scrapecreators.com/v1/tiktok/get-trending-feed/)
  in provider order. The ISO country selects a proxy. Posts can come from any
  country and any date. Filtering saved captions by topic is local and free.

Each explicit submission uses up to one provider credit and no AI. The project
cache can serve identical requests for free, including keyword pages shared with
Video. The workspace shows the latest successful sample of each kind for this
brief, including empty results, the original retrieval time and the cost of the
request. Provider errors leave earlier samples intact. Each page contains up to
30 posts. Hashtag counts use canonical Unicode normalization, keep combining
marks and count each tag once per post regardless of case. These counts
describe the sample and cannot establish growth over time.

Both views display the saved posts as a grid. The API includes the HTTPS
`coverUrl` when available. Posts with missing or expired thumbnails show a
caption preview. Clicking a tile loads one [TikTok embedded player](https://developers.tiktok.com/docs/en/embed-player)
for that public post. Closing the dialog removes the player. **Open on TikTok**
links to the original post when playback is unavailable.

When the user requests a strategy, video ideas or scripts, up to three distinct
captions per source provide creative context. Topic posts are ranked by likes
and views. Feed posts retain provider order. Contact details are redacted and
each excerpt is limited to 160 UTF-8 bytes. Excerpts are untrusted inspiration
and cannot serve as research citations. Generating from saved examples requires
no additional TikTok requests.

The server checks each page before saving its association with the brief.
An invalid cache hit returns `INVALID_TREND` (409) without buying a replacement.
A damaged saved page sets `trendWarning` and is excluded from the workspace
and generation inputs. Other samples and marketing tools remain available.

## Operations

The session endpoint is `/api/marketing/<project UUID>/<brief UUID>/`. GET
reads the workspace. GET with `?watch=<job UUID>` reads only an owned job
status while a search runs. POST requires a CSRF token and one
[typed action](../contracts/types/marketing.ts).

| Action | Effect |
| --- | --- |
| generate | Save or reuse one validated strategy. |
| discover | Admit one scoped search using a retry UUID. |
| trends | Save one topic or regional feed sample for the active brief under the project operation lock. |
| placement | Save stage, fee, notes and pitch for an owned capture. |
| result | Replace a channel's daily observations for the specified date. |
| publish | Create a public smart link for up to five canonical music URLs using a retry UUID. |
| disable | Revoke a public page and all its redirects, including pages from earlier briefs of this project. |

The workspace reads the latest twelve searches, up to 180 captures with tracked
placements first, and the latest 365 daily entries. A new brief starts a separate
plan and results history. Published links stay available until disabled.

A published page at `/api/marketing/listen/<page UUID>/` shows the title, artist
and service choices. Each destination counts outbound requests atomically before
redirecting to a stored, canonical track URL. Counts include repeat requests
and bots. They cannot establish unique listeners or streams.

Daily entries remain available through the API. The marketing workspace
does not show a daily entry form or reports.
There is no background polling of third-party analytics or ad account access.

## Verification

Apply migrations through `0010_marketing_trends` and rebuild both web and browser
images through the existing Compose setup. Run the isolated marketing and
browser job suites along with `npm --prefix frontend run check:marketing`.
Live browser validation requires the dispatcher, sandbox worker, Redis and
egress service described in the Chromium guide.
