# GO TO TRENDS technology stack

GO TO TRENDS uses a **modular monolith**. One Django application owns the
campaign data and business logic. Distributed workers process browser research
and media jobs asynchronously. A separate GPU server generates video clips
and transcribes lyrics.

## Web application

| Component | Technologies | Role |
| --- | --- | --- |
| [Frontend](../frontend/package.json) | React, TypeScript, Vite, Tailwind CSS | React renders the board and campaign tools. Vite builds the app and processes its styles. |
| [Backend](../backend/core/) | Python, Django | Domain modules manage projects, briefs, creators, campaigns, marketing and video production. |
| [APIs](architecture.md#request-paths) | Strawberry GraphQL, Django HTTP views | GraphQL handles project queries and campaign edits. HTTP endpoints handle sign-in, uploads, research controls and media transfers. |
| [Live updates](../backend/asgi.py) | Uvicorn, Django Channels, WebSockets | Uvicorn runs the ASGI application. The research viewer receives browser events and frames over WebSockets. |
| [Authentication](setup.md#configure-google-sign-in) | Django sessions, django-allauth, Google OAuth | Django sessions identify each guest or account. Optional Google sign-in keeps projects accessible across devices. |
| [Storage](../compose.yaml) | PostgreSQL, persistent file storage | PostgreSQL stores project revisions, job state and credit records. The server stores media and browser artifacts on disk. |

## AI and media

| Task | Technologies | Role |
| --- | --- | --- |
| [Campaign planning](intake.md) | Claude, Qwen, Ollama | The live demo uses Claude to draft briefs, scripts and promotional copy. A local deployment can run Qwen through Ollama. |
| [TikTok research](creators.md) | ScrapeCreators | Supplies creator profiles, recent posts, audience reports and trend samples for requested searches. |
| [Audio processing](../infrastructure/video-worker/README.md) | yt-dlp, FFmpeg, Whisper | The worker retrieves audio for supported links. The web server prepares the track and identifies its loudest 15 seconds. Whisper returns time-stamped lyrics. |
| [Scene generation](video.md#generate-scenes) | LTX-Video, ComfyUI, NVIDIA GPU | The GPU worker submits each visual prompt to ComfyUI and returns the generated clip to the web server. |
| [Final render](video.md#choose-the-audio-and-export) | FFmpeg | The web server combines scenes, text and audio into a 15-second vertical MP4 at 1080 × 1920 and 24 fps. |

## How background jobs run

**Browser research** uses Celery and Redis. Django saves the job and an
outbox entry in one PostgreSQL transaction. The dispatcher sends the job to
the Redis queue. A Celery worker uses Playwright to control sandboxed Chromium.
The browser accesses public pages through a dedicated proxy. A second Redis instance
holds recent frames for the live viewer.

**Video generation** uses an authenticated HTTPS API. The GPU worker polls
the web server for soundtrack, transcription and scene jobs. It claims a job,
processes it and uploads the result or reports a failure. The demo runs this
worker on a Windows PC with an NVIDIA RTX 3080 Ti.

## Deployment

Docker Compose runs the backend services. Nginx serves the compiled frontend
and forwards API and WebSocket traffic to Django. Separate GitHub Actions
workflows publish frontend and backend images to GitHub Container Registry
and deploy them independently.

[Architecture and API](architecture.md) · [Local setup](setup.md) · [Deployment guide](deployment.md)
