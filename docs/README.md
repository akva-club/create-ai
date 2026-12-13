# GO TO TRENDS documentation

GO TO TRENDS turns a song or video into a TikTok campaign. The artist can
edit a single brief, choose creators, schedule posts, compare costs and
export a 15-second video.

**For HACKSTAGE reviewers** · [How we built it with AI](prompt-history/README.md)
connects original prompts to code changes, examples and test results.
[Open the live demo](https://tiktok.akva.club/) to explore the board.
Choose **skip the brief** to look around without an account or a link.

## Plan a campaign

Start with [a link or an audio file](intake.md). The five tools share the
brief and can be opened in any order. Opening a tool does not authorize a
paid search.

| Task | Guide |
| --- | --- |
| Find creators and understand TikTok lookup costs | [Creators and credits](creators.md) |
| Set a reserve, compare quotes and track expenses | [Budget](budget.md) |
| Schedule posts, revise a script or record results | [Content plan](campaign-integration.md) |
| Use a script or research idea to make an MP4 | [Video](video.md) |
| Explore trends, draft pitches and track listening links | [Marketing](marketing.md) |

The artist sends invitations, publishes TikTok posts and buys ads outside
the app. Publishing a listening link creates a public page inside the app.

## Run and maintain the project

| Task | Guide |
| --- | --- |
| Start the local stack and configure optional services | [Setup](setup.md) |
| Follow a request through Django, PostgreSQL and the workers | [Architecture and API](architecture.md) |
| Check a build or reproduce the hackathon verification | [Testing](testing.md) |
| Deploy images and diagnose failures | [Deployment and recovery](deployment.md) |
| Check licenses and fixture provenance | [Notices](notices.md) |

[GraphQL schema](../contracts/graphql/) · [TypeScript contracts](../contracts/types/) ·
[Frontend modules](../frontend/README.md) · [GPU worker setup](../infrastructure/video-worker/README.md)
