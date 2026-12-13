# From an idea to an MP4

A saved project can start from the brief, a research idea, a reference
video or one unpublished calendar post. Select one source. A text model
writes the template, a separate GPU worker generates clips, and the web
service renders the final video with FFmpeg.

Check [model limits](setup.md#enable-features-as-needed) and
[worker configuration](../infrastructure/video-worker/README.md) before
starting a generation. The default Ollama output cap is below the request
size for templates and lyric matching.

## Research an idea

1. In **Video**, review the suggested searches or enter one to three
   distinct queries. Choose 7 or 30 days. `ideaResearchPlan` estimates the
   cost without starting a search.
2. `runIdeaResearch` requests up to one [provider credit](creators.md) per
   query. It merges duplicates, checks dates and ranks up to 30 posts. The
   model receives a smaller set of redacted captions and can write up to
   three ideas, one per call.
3. Inspect the referenced posts before selecting an idea. A model failure
   can leave a usable paid sample. `regroupIdeaResearch` requests new ideas
   from that sample without another provider lookup. An empty sample has
   no posts to regroup.

## Generate scenes

Choose the brief or a saved reference in Video, or select **Start generation**
on a [calendar post](campaign-integration.md#generate-and-revise). For a
post the server verifies the run, revision and script ID and reads the saved
shots. A pending batch prevents another submission for that same post.

A successful `createVideoTemplate` saves three scene descriptions and queues
three `CLIP` jobs together. The [format](../backend/core/videos/contracts.py)
sets the final timing.

| Scene | Time | Purpose |
| --- | --- | --- |
| Hook | 0–3 s | Give the viewer a reason to stop scrolling |
| Development | 3–11 s | Show the main action |
| Question | 11–15 s | Invite a response |

The progress panel above **Credits** follows jobs across projects. Open
**Scenes** to review text and motion, edit a visual prompt or regenerate a
failed scene. Each visual prompt is limited to 1,000 characters. Changing
one scene can leave the other two clips intact.

## Choose the audio and export

A link project can queue a `SOUNDTRACK` job. For Spotify and Apple Music the
worker searches YouTube by artist and title. Listen to the result to confirm
the recording. An uploaded song goes directly to a `LYRICS` job. Whisper
provides timed lines that can guide scene text and prompts.

Select an MP3 or WAV with at least 15 seconds left after the chosen offset.
Check the words under each scene. Matching clips to lyrics requests new
prompts and queues clips. Wait until each scene has a ready clip and there
are no pending changes, then select **Create MP4**.

The [server render](../backend/core/videos/renders.py) produces a 15-second
1080 × 1920 MP4 at 24 fps. Each render has its own record. Use **Open in
editor** on a ready version to edit it in the browser or **Download MP4**
to keep the file. Publishing on TikTok is a separate action.

## If progress stops

The [worker](../infrastructure/video-worker/worker.py) polls
`POST /api/videos/worker/jobs/claim` using `VIDEO_WORKER_TOKEN`.
A 204 response means the queue is empty. A 503 indicates missing server
configuration and a 401 indicates a rejected token. Check `VIDEO_API` on the
worker if the wrong server is receiving requests.

[Job records](../backend/core/videos/jobs.py) progress from `QUEUED` through
`RUNNING` to `READY` or `FAILED`. A new claim returns jobs abandoned for over
30 minutes to the queue. An MP4 has its own `RENDERING`, `READY` or `FAILED`
state. A ready clip alone cannot be downloaded as a finished campaign video.
