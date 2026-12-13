# Team commits and pull requests

[Team story](README.md) · [Development prompts](development.md) · [Model instructions](model-prompts.md)

On 12–13 December 2026, three authors contributed **95 non-merge commits**
to [the reviewed version of main](https://github.com/akva-club/create-ai/commit/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7). **65** carry a
`Co-Authored-By: Claude Opus 5.5` trailer. A dash means the credit is absent.
Git records attribution, so these counts cannot tell us how much code an
assistant wrote or whether someone used other tools.

[Andrii Marchenko](#andrii-marchenko) · [YuraRR](#yurarr) · [dxxdimaxxd](#dxxdimaxxd) · [20 pull requests](#pull-requests) · [Verify the counts](#verify-the-counts)

## Andrii Marchenko

**What happens when a model follows the prompt and the app still rejects the answer?**
[PR #5](https://github.com/akva-club/create-ai/pull/5) records a live answer
that used “target audience”. The validator prohibited a word the prompt
had never mentioned. Andrii [gave both the same word list](https://github.com/akva-club/create-ai/commit/f7c36c393040367b35b018396dcf66dd8b1fddc9),
then [fixed a second rejection](https://github.com/akva-club/create-ai/commit/9bf5434be271f3cb54b8f61bc631ab9f2e881aa8) involving very short captions.

> A short caption inside a longer hook no longer counts as a copy.

[Commit message](https://github.com/akva-club/create-ai/commit/9bf5434be271f3cb54b8f61bc631ab9f2e881aa8) · [Examples that pass and fail](https://github.com/akva-club/create-ai/blob/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7/backend/core/tests/test_copy.py#L70-L86)

<details>
<summary>All 54 commits by Andrii Marchenko · 25 with Claude credited</summary>

| Date | Commit | Git subject | Claude credited |
| --- | --- | --- | --- |
| 12 Dec | [`87b36fd`](https://github.com/akva-club/create-ai/commit/87b36fda0bf4894d968d1c4e28d00ab5ad4c353a) | Initialize AKVA CLUB BASE backend scaffold | — |
| 12 Dec | [`969af7b`](https://github.com/akva-club/create-ai/commit/969af7b944355ce36abca4b0091aa90d9290ed4a) | Build modular containerized API with explicit generation errors | — |
| 12 Dec | [`36d6923`](https://github.com/akva-club/create-ai/commit/36d69236ec814a4786773091487f3d6055257644) | Add ScrapeCreators integration, scoring and idea research core | Yes |
| 12 Dec | [`2dce840`](https://github.com/akva-club/create-ai/commit/2dce840aeb755bda8a9b059cb24e806c57542b72) | Add provider credit ledger, cached gateway and balance command | Yes |
| 12 Dec | [`921874b`](https://github.com/akva-club/create-ai/commit/921874b2e262e2af91702b8400855791bfb39c1e) | Use Google and Apple authentication across the application | — |
| 12 Dec | [`169357e`](https://github.com/akva-club/create-ai/commit/169357ef2228a4b678b25ab1906ec0ab3c206a61) | Keep the release board accessible before sign-in | — |
| 12 Dec | [`8624965`](https://github.com/akva-club/create-ai/commit/862496530fdf5e1aa6efe42caa10e9ac79d06f40) | Split provider integration into single-purpose components | Yes |
| 12 Dec | [`0afdfa0`](https://github.com/akva-club/create-ai/commit/0afdfa05c95d7b1ee7c28b5864a1cff0264e33ac) | Add creator search, audience verification and metric refresh | Yes |
| 12 Dec | [`d5cda57`](https://github.com/akva-club/create-ai/commit/d5cda579b05b64868fe3ba48299d21e5bcba0d7d) | Enrich search candidates in parallel and report private accounts | Yes |
| 12 Dec | [`f7c36c3`](https://github.com/akva-club/create-ai/commit/f7c36c393040367b35b018396dcf66dd8b1fddc9) | Share copy rules between model prompts and validation | Yes |
| 12 Dec | [`9bf5434`](https://github.com/akva-club/create-ai/commit/9bf5434be271f3cb54b8f61bc631ab9f2e881aa8) | Extract copied-caption detection and ignore short captions | Yes |
| 12 Dec | [`55116b2`](https://github.com/akva-club/create-ai/commit/55116b2a26686fe4115d8024c265fed850c3d50d) | Add idea research: plan, run, regroup and pinned ideas | Yes |
| 12 Dec | [`098c45c`](https://github.com/akva-club/create-ai/commit/098c45ca963f7f8a33c73e0722351424742c8d06) | Connect home task input to Qwen and source inspection | — |
| 12 Dec | [`42801ac`](https://github.com/akva-club/create-ai/commit/42801ac90d74c5a9b225642815759ac1b49ca8f3) | Separate idea writing, typed research plans and pinned ideas | Yes |
| 12 Dec | [`f395f48`](https://github.com/akva-club/create-ai/commit/f395f48e61934e506d48bb115ab8048f759b5b69) | Add the testing flow and a paid end-to-end smoke over HTTP | Yes |
| 12 Dec | [`adc83eb`](https://github.com/akva-club/create-ai/commit/adc83eb5d9359e64dc84ea556e386f9a40071f18) | Add sandboxed Chromium research and migration delivery plan | — |
| 12 Dec | [`fb83fbb`](https://github.com/akva-club/create-ai/commit/fb83fbb3a4bca11a52b4939c6a8cb1f223b127ce) | Use isolated fixtures for board summary regression checks | — |
| 12 Dec | [`22d95bd`](https://github.com/akva-club/create-ai/commit/22d95bdf651ef9646be8874ff2ebcac4b78309f0) | Deploy frontend and backend images independently with GitHub Actions | — |
| 12 Dec | [`e40ed24`](https://github.com/akva-club/create-ai/commit/e40ed244895e35183d4d35b4b56cc36941f293f0) | Report existing frontend port ownership before deployment | — |
| 12 Dec | [`437a853`](https://github.com/akva-club/create-ai/commit/437a8534824655e9333cf40d308be6222b414b84) | Use a dedicated frontend port and fix Compose migration invocation | — |
| 12 Dec | [`57617be`](https://github.com/akva-club/create-ai/commit/57617be826997a809ac5af59a5e292ad30a3ec30) | Expose the deployment directory and validate frontend port configuration | — |
| 12 Dec | [`029d8f2`](https://github.com/akva-club/create-ai/commit/029d8f2f12bcfffaadaad5c75fa5c922fb801ebd) | Configure production authentication across trusted application subdomains | — |
| 12 Dec | [`379eee3`](https://github.com/akva-club/create-ai/commit/379eee35e212966c41012ac750aff674b4f31b52) | Support explicit restoration of previous server database configuration | — |
| 12 Dec | [`55051c0`](https://github.com/akva-club/create-ai/commit/55051c0992f1764b590c6b59f7d0c4fc596502be) | Inspect the configured HTTPS ingress and protect restoration backups | — |
| 12 Dec | [`d527fe5`](https://github.com/akva-club/create-ai/commit/d527fe5f304d41a75dc53f2a6d6bbefb387978ec) | Smoke every API operation and fix the failures it found | Yes |
| 12 Dec | [`56a12b0`](https://github.com/akva-club/create-ai/commit/56a12b001f8b121854090e6f94acb5528449ba81) | Configure Google-only sign-in and frontend HTTPS ingress | — |
| 12 Dec | [`05d9eee`](https://github.com/akva-club/create-ai/commit/05d9eeef5c5c3119543c2c31863c207f557ad507) | Keep intake sources across turns, allow quoted names, null failed research data | Yes |
| 12 Dec | [`25ae075`](https://github.com/akva-club/create-ai/commit/25ae075ec5fa3622127fe9953dc8b23573fdbc41) | Stop deployments from managing the HTTPS ingress | Yes |
| 12 Dec | [`43f7d0d`](https://github.com/akva-club/create-ai/commit/43f7d0d67931a662e68e5003d03a347c566310fb) | Keep account conversations, confirmed facts and history on the server | Yes |
| 12 Dec | [`e453664`](https://github.com/akva-club/create-ai/commit/e45366406d9c87c2289d33f2e9b652153b6cc557) | Keep a saved brief marked as saved when its chat reopens | Yes |
| 12 Dec | [`355fb51`](https://github.com/akva-club/create-ai/commit/355fb514e470d115dbe4e9e843483de8c46fd8fe) | Show creator avatars, readable warnings and flag-based audience countries | Yes |
| 12 Dec | [`aab55a3`](https://github.com/akva-club/create-ai/commit/aab55a37b81f1069826344494f222d6b8dada9b1) | Shorten the unchecked audience notice and drop the provider-estimate badge | Yes |
| 12 Dec | [`914e367`](https://github.com/akva-club/create-ai/commit/914e36736adb39c8b676cba7340b96e67b1eaaad) | Show live creator search progress, provider credits and inactive creators | Yes |
| 12 Dec | [`e33ddf3`](https://github.com/akva-club/create-ai/commit/e33ddf31623718892624345a92bb395c2900aa09) | Compact creator cards and match notice colors to the site palette | Yes |
| 12 Dec | [`fc4ff46`](https://github.com/akva-club/create-ai/commit/fc4ff468dc27bb0e9bf204f5feb4f5355f6474db) | Show a loading spinner instead of Running on the content plan | Yes |
| 12 Dec | [`d00c307`](https://github.com/akva-club/create-ai/commit/d00c307a1094d0173e5af7f977e79933260969d1) | Show running statuses as Loading with a spinner on every page | Yes |
| 12 Dec | [`5c6241a`](https://github.com/akva-club/create-ai/commit/5c6241a4a3a3aad2cb50bf9dbbe7e6deb5a465b6) | Generate a track brief and open the release board from one link | — |
| 12 Dec | [`87fcff7`](https://github.com/akva-club/create-ai/commit/87fcff75eaef6d4c9b4b60a26001306149233bc9) | Size Ollama context for short prompts and show brief recommendations on cards | — |
| 12 Dec | [`bfd0ced`](https://github.com/akva-club/create-ai/commit/bfd0cedc7acfe7c38fe306414f475e779451ab2b) | Reduce release prompt size and constrain country syntax without enumerating every market | — |
| 12 Dec | [`1008da0`](https://github.com/akva-club/create-ai/commit/1008da05a21d38e2d697b99676da30e645ff9a52) | Preserve the reserve when updating the release budget in chat | — |
| 12 Dec | [`e80d8b0`](https://github.com/akva-club/create-ai/commit/e80d8b06109d0746ac58ffc98f00300596451d71) | Bound budget copy like other actions and keep the server model warm between requests | — |
| 12 Dec | [`f735789`](https://github.com/akva-club/create-ai/commit/f735789b5de21e5fe5682db8537ff8b98bb61b90) | Build track briefs and research ideas in model calls of at most a minute | Yes |
| 12 Dec | [`fe43b81`](https://github.com/akva-club/create-ai/commit/fe43b8173a9171c71c2ed314d519efbd6bad760c) | Keep unknown source fields as null in brief draft responses | Yes |
| 12 Dec | [`41eb84f`](https://github.com/akva-club/create-ai/commit/41eb84f399d102a2ffeb0ac888cdf06257d4fcfe) | Generate with Claude when LLM_PROVIDER is claude | Yes |
| 12 Dec | [`9be9e2d`](https://github.com/akva-club/create-ai/commit/9be9e2d0d03334df34ff49ba4e3fe2ef078ece76) | Remove the next-step guidance and chat from section cards | Yes |
| 12 Dec | [`0c8e55f`](https://github.com/akva-club/create-ai/commit/0c8e55f334a4be46bc93e726f95379a28fbb19dc) | Make release blocks independent with optional planning evidence | — |
| 12 Dec | [`e8ccb75`](https://github.com/akva-club/create-ai/commit/e8ccb753ce1be86af04853c00d08bb5c2f364d63) | Add release marketing, campaign budgets and editable content plans | — |
| 13 Dec | [`fed114d`](https://github.com/akva-club/create-ai/commit/fed114d6fea87b22fd95445b3a1c347fe3225e92) | Require Git pulls before and after edits and resolve conflicts | — |
| 13 Dec | [`8034ee7`](https://github.com/akva-club/create-ai/commit/8034ee7ed4c2ed8dca73e11b6a4ee77c1ddbc09e) | Tailor promotion briefs to source metadata and simplify campaign tools | — |
| 13 Dec | [`19bad27`](https://github.com/akva-club/create-ai/commit/19bad2760316d812b9d261f98f454e7ee6ff36d3) | Continue briefs from metadata when artist research fails and render Chromium in dark mode | — |
| 13 Dec | [`8316329`](https://github.com/akva-club/create-ai/commit/831632971392c35b32eac94edcc3a16bbe47436d) | Add TikTok trends to campaign planning and improve artist research | — |
| 13 Dec | [`662929a`](https://github.com/akva-club/create-ai/commit/662929a97cec9dee2d2e7b6f8bac413ea2645e19) | Find creators by video topic and simplify campaign planning | — |
| 13 Dec | [`2e66721`](https://github.com/akva-club/create-ai/commit/2e66721c96941660b0dac1d8765c7ef0dc67b4b1) | Preview TikTok trends, refine creator filters and show AI progress | — |
| 13 Dec | [`6ab3e1a`](https://github.com/akva-club/create-ai/commit/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7) | Generate videos from campaign posts and improve TikTok research | — |

</details>

## YuraRR

**What should the artist see while waiting for the first answer?**
YuraRR first [opened the chat when the reply arrived](https://github.com/akva-club/create-ai/commit/b15af55217232976e8f687dda3018672f67259c2),
then [opened it on send](https://github.com/akva-club/create-ai/commit/7567b66cb6de827f0bdfcedd9bea344a38c95e95). Once the server could save individual
steps, the chat could show precisely where generation had stopped.

> A failed step keeps its error and retry in the chat, and the link stays
> in the field to start over.

[Commit message](https://github.com/akva-club/create-ai/commit/23710217b6b096132521bcebd8f4e4f1b311118f) · [Retry sends the draft token](https://github.com/akva-club/create-ai/blob/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7/frontend/src/board/AskBox.tsx#L206-L221)

<details>
<summary>All 22 commits by YuraRR · 21 with Claude credited</summary>

| Date | Commit | Git subject | Claude credited |
| --- | --- | --- | --- |
| 12 Dec | [`74fb0d5`](https://github.com/akva-club/create-ai/commit/74fb0d5ffe44fdba5a921dcaf56288c038a29925) | Add frontend: board main screen with camera flight transitions | — |
| 12 Dec | [`ea16193`](https://github.com/akva-club/create-ai/commit/ea16193df4d8b57ee29916c90988cf3a7b6703c2) | Add feed, marketing and brief persistence to frontend board | Yes |
| 12 Dec | [`5df5bf2`](https://github.com/akva-club/create-ai/commit/5df5bf20a473d841338d0af9ea82a3d01fff960b) | Add Google sign-in and sidebar sections/archive to frontend | Yes |
| 12 Dec | [`0d9249a`](https://github.com/akva-club/create-ai/commit/0d9249a17e1d259fcf1a5c243e3eb64f4769196b) | Add release sections with an opt-in mock project API | Yes |
| 12 Dec | [`11cd550`](https://github.com/akva-club/create-ai/commit/11cd5502f26559270d411852a6231185b1463b7c) | Group frontend by domain on top of the contract-based API | Yes |
| 12 Dec | [`4cd40e7`](https://github.com/akva-club/create-ai/commit/4cd40e734e035991b4e3e5381e89bb3e509e34a8) | Add guest drafts, section card summaries and a mock dev launcher | Yes |
| 12 Dec | [`2822c75`](https://github.com/akva-club/create-ai/commit/2822c755bf39b375824f3c0a4c4325786cf23005) | Add resizable sidebar, analysis stop button and full-height brief chat | Yes |
| 12 Dec | [`f73d2f1`](https://github.com/akva-club/create-ai/commit/f73d2f18a2a3ce0f1f0e7c85d4805d5debd8e889) | Run the brief as an intake chat with a bounded message window | Yes |
| 12 Dec | [`b15af55`](https://github.com/akva-club/create-ai/commit/b15af55217232976e8f687dda3018672f67259c2) | Open the intake chat with its first reply and keep message send times | Yes |
| 12 Dec | [`7567b66`](https://github.com/akva-club/create-ai/commit/7567b66cb6de827f0bdfcedd9bea344a38c95e95) | Open the intake chat on send and morph the input row between chat stages | Yes |
| 12 Dec | [`bb93570`](https://github.com/akva-club/create-ai/commit/bb9357085f41442b0f27783a18ac8003e6e0dd51) | Stretch wide board cards to the window height and steady the board flight | Yes |
| 12 Dec | [`2371021`](https://github.com/akva-club/create-ai/commit/23710217b6b096132521bcebd8f4e4f1b311118f) | Open the intake chat on send with the brief progress inside it | Yes |
| 12 Dec | [`ccd2f84`](https://github.com/akva-club/create-ai/commit/ccd2f84e5c03e3429f8860ed5fc79ab989b0611b) | Attach WAV/MP3 on the start field and keep it centred when the panel toggles | Yes |
| 12 Dec | [`9230c63`](https://github.com/akva-club/create-ai/commit/9230c633393453cee96cb6d60880cc1a9a41c31c) | Move credits to the sidebar and add house Select, skeletons and plan calendar | Yes |
| 12 Dec | [`201e7a2`](https://github.com/akva-club/create-ai/commit/201e7a29be9c4d3285279a973f99fb8a1da702a3) | Keep the chat in place when switching to a release with a known brief | Yes |
| 12 Dec | [`9fe6f1f`](https://github.com/akva-club/create-ai/commit/9fe6f1f3816e50982c108ad9d732d018b7e063a7) | Give plan calendar days separate cards and truncate long handles | Yes |
| 13 Dec | [`cd515b5`](https://github.com/akva-club/create-ai/commit/cd515b5c1b986df9f8c7b0020115b51f112f98d0) | Add clip editor, header art and board styling updates | Yes |
| 13 Dec | [`7d04c95`](https://github.com/akva-club/create-ai/commit/7d04c95fff6278a585e3cbbd1edd1d4a9222a4c4) | Restyle the board flight, section bar and chat panel on the shared dark surface | Yes |
| 13 Dec | [`e5d30ad`](https://github.com/akva-club/create-ai/commit/e5d30addd43941e9363e787e2eb8d3feb5f3b5da) | Add phone layout with card zoom, swipe back and fading card text | Yes |
| 13 Dec | [`5e32ccc`](https://github.com/akva-club/create-ai/commit/5e32ccc5f6bb726b586580571481b0d351e9884a) | Open any ready render in the clip editor | Yes |
| 13 Dec | [`3fc1168`](https://github.com/akva-club/create-ai/commit/3fc11689bc648dcb0d497089081579914d8946a2) | Fly phone cards like the wide board and move phone controls to the screen edges | Yes |
| 13 Dec | [`63a9df5`](https://github.com/akva-club/create-ai/commit/63a9df59d12aa7ddc53ace58a532d43ad6c25942) | Rename the app to GO TO TRENDS and add a trend favicon | Yes |

</details>

## dxxdimaxxd

**What can “make it like this” mean when the user pastes a TikTok link?**
dxxdimaxxd first [asked the artist to describe an unseen example](https://github.com/akva-club/create-ai/commit/e4cdf80664b36480757c7ce0cc77b9dc9679643a).
A [later change](https://github.com/akva-club/create-ai/commit/05b6900a6bc6b65309bf7ca0915536087e8b2d0e) lets the artist approve the cost of reading
its public metadata. The model gets a reference while the project keeps
its original track.

> Without consent the turn fails with SPEND_CONFIRMATION_REQUIRED before any
> lookup.

[Commit message](https://github.com/akva-club/create-ai/commit/05b6900a6bc6b65309bf7ca0915536087e8b2d0e) · [One lookup across two messages](https://github.com/akva-club/create-ai/blob/6ab3e1a020fd12e91047d9d7eb9889f4af621cc7/backend/core/tests/test_track_brief.py#L488-L545)

<details>
<summary>All 19 commits by dxxdimaxxd · 19 with Claude credited</summary>

| Date | Commit | Git subject | Claude credited |
| --- | --- | --- | --- |
| 13 Dec | [`acb86f9`](https://github.com/akva-club/create-ai/commit/acb86f9d77b043582568a58bb7af30d4448bac59) | Make the release chat apply edits itself and remember the conversation | Yes |
| 13 Dec | [`faf43a2`](https://github.com/akva-club/create-ai/commit/faf43a2fa8c82c0b667fb7aadfbc4a97e3347202) | Let the release chat see the open tab and edit only on request | Yes |
| 13 Dec | [`c33af0a`](https://github.com/akva-club/create-ai/commit/c33af0ad69be408533c3c2d93544b57d22eee1ec) | Add the video studio backend with ffmpeg card renders and adaptive Claude thinking | Yes |
| 13 Dec | [`7d95269`](https://github.com/akva-club/create-ai/commit/7d952690ef7b43c9f4d08ba4a91ab1669aefdb71) | Keep full brief lists valid and apply 'this' edits to the open card | Yes |
| 13 Dec | [`402ec01`](https://github.com/akva-club/create-ai/commit/402ec01b9a2d9275ebf7d68c84ff79afd5ff6719) | Keep upload and browser data owned by the container user on every deploy | Yes |
| 13 Dec | [`e4cdf80`](https://github.com/akva-club/create-ai/commit/e4cdf80664b36480757c7ce0cc77b9dc9679643a) | Date chat plans by the user's calendar and ask about unopened links | Yes |
| 13 Dec | [`139aada`](https://github.com/akva-club/create-ai/commit/139aadae8cc6169bb32e28b43a97e5654fbdec07) | Generate scene clips and link soundtracks on a local GPU worker | Yes |
| 13 Dec | [`0dca59e`](https://github.com/akva-club/create-ai/commit/0dca59e583225dcc5b06b241cf098b918bfb6b5d) | Find Spotify and Apple Music songs on YouTube for the soundtrack | Yes |
| 13 Dec | [`a6a049d`](https://github.com/akva-club/create-ai/commit/a6a049d1ba2dc11736c98d55b16cd18ac6524db1) | Hide the song re-download and make Create MP4 the main action | Yes |
| 13 Dec | [`0b98585`](https://github.com/akva-club/create-ai/commit/0b985851701fbbe9ccc4cbbfdb64b5008309333b) | Match scene texts and clips to the song's lyrics | Yes |
| 13 Dec | [`e627aab`](https://github.com/akva-club/create-ai/commit/e627aab2256127d73f68d6a9ea104017bb385160) | Default the video worker to LTX 2B and ask for detailed LTX prompts | Yes |
| 13 Dec | [`9f9af45`](https://github.com/akva-club/create-ai/commit/9f9af453cfc2b71848b22270f24b4d0b717813d1) | Walk the video section through idea, clip and editor steps | Yes |
| 13 Dec | [`0a85a65`](https://github.com/akva-club/create-ai/commit/0a85a65934b5dbcf7bae767aefa1d0d269747da9) | Prepare the song when the project is created and build templates on its lyrics | Yes |
| 13 Dec | [`b90f2be`](https://github.com/akva-club/create-ai/commit/b90f2be4e74b62e958cd3b2f702001cf3221924c) | Show clip progress above the credits wherever the user is | Yes |
| 13 Dec | [`05b6900`](https://github.com/akva-club/create-ai/commit/05b6900a6bc6b65309bf7ca0915536087e8b2d0e) | Read TikTok links in release chat through ScrapeCreators as references | Yes |
| 13 Dec | [`957537f`](https://github.com/akva-club/create-ai/commit/957537fefb186eff22d09752b7b1d89cb854f299) | Let the release chat see and change the budget allocation | Yes |
| 13 Dec | [`3bdc075`](https://github.com/akva-club/create-ai/commit/3bdc075bf0f5d9d5158fa8941b39009f48e2f9d5) | Give the promotion chat test an explicit edit intent | Yes |
| 13 Dec | [`fb6ea98`](https://github.com/akva-club/create-ai/commit/fb6ea989c7236e80afdd3b80ac73cda4efa59826) | Keep the clip check until an MP4 is made and never open the video by force | Yes |
| 13 Dec | [`9bc6fd0`](https://github.com/akva-club/create-ai/commit/9bc6fd08f81e830b693ba24923516a11b7e90640) | Identify uploaded songs without an artist tag | Yes |

</details>

## Pull requests

The 20 merged requests below were opened by `AndreiuMarchenko`. Each
description includes a “Generated with Claude Code” credit. They add
context to the commits above, especially the [conversation memory rules](https://github.com/akva-club/create-ai/pull/12),
[step-by-step generation](https://github.com/akva-club/create-ai/pull/17)
and the [missing values that broke the draft screen](https://github.com/akva-club/create-ai/pull/18).

<details>
<summary>All 20 merged pull requests</summary>

| Pull request | GitHub title |
| --- | --- |
| [#1](https://github.com/akva-club/create-ai/pull/1) | Add ScrapeCreators integration, scoring and idea research core |
| [#2](https://github.com/akva-club/create-ai/pull/2) | Add provider credit ledger, cached gateway and balance command |
| [#3](https://github.com/akva-club/create-ai/pull/3) | Split provider integration into single-purpose components |
| [#4](https://github.com/akva-club/create-ai/pull/4) | Add creator search, audience verification and metric refresh |
| [#5](https://github.com/akva-club/create-ai/pull/5) | Share copy rules between model prompts and validation |
| [#6](https://github.com/akva-club/create-ai/pull/6) | Add idea research: plan, run, regroup and pinned ideas |
| [#7](https://github.com/akva-club/create-ai/pull/7) | Separate idea writing, typed research plans and pinned ideas |
| [#8](https://github.com/akva-club/create-ai/pull/8) | Add the testing flow and a paid end-to-end smoke over HTTP |
| [#9](https://github.com/akva-club/create-ai/pull/9) | Smoke every API operation and fix the failures it found |
| [#10](https://github.com/akva-club/create-ai/pull/10) | Keep intake sources across turns, allow quoted names, null failed research data |
| [#11](https://github.com/akva-club/create-ai/pull/11) | Stop deployments from managing the HTTPS ingress |
| [#12](https://github.com/akva-club/create-ai/pull/12) | Keep account conversations, confirmed facts and history on the server |
| [#13](https://github.com/akva-club/create-ai/pull/13) | Keep a saved brief marked as saved when its chat reopens |
| [#14](https://github.com/akva-club/create-ai/pull/14) | Compact creator cards and match notice colors to the site palette |
| [#15](https://github.com/akva-club/create-ai/pull/15) | Show a loading spinner instead of Running on the content plan |
| [#16](https://github.com/akva-club/create-ai/pull/16) | Show running statuses as Loading with a spinner on every page |
| [#17](https://github.com/akva-club/create-ai/pull/17) | Build track briefs and research ideas in model calls of at most a minute |
| [#18](https://github.com/akva-club/create-ai/pull/18) | Keep unknown source fields as null in brief draft responses |
| [#19](https://github.com/akva-club/create-ai/pull/19) | Switchable Claude generator |
| [#20](https://github.com/akva-club/create-ai/pull/20) | Remove section card guidance and chat |

</details>

## Verify the counts

The tables follow Git's reverse log order and use author dates. A full
clone includes three additional merges by dxxdimaxxd, [`d4a5b68`](https://github.com/akva-club/create-ai/commit/d4a5b68a3523439312dbd9944199bc5409c5f345),
[`87eb2dd`](https://github.com/akva-club/create-ai/commit/87eb2ddceb5669162874fe4c07e91be925d9f91b) and [`f86e4df`](https://github.com/akva-club/create-ai/commit/f86e4dfdbb53b586cc2465c7d4edd3bc0387187a). We excluded those merges
and counted each commit reachable from the reviewed revision once.

```sh
git shortlog -sn --no-merges 6ab3e1a
git shortlog -sn --no-merges --grep='^Co-Authored-By: Claude' 6ab3e1a
git log 6ab3e1a --no-merges --reverse --format='%as %h %an %s'
git show -s --format=%B 9bf5434 2371021 05b6900
```
