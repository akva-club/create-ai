# GO TO TRENDS

**HACKSTAGE hackathon submission** · AKVA CLUB · [Open the live demo](https://tiktok.akva.club/)

[How we built it with AI](docs/prompt-history/README.md) · [Project documentation](docs/README.md)

GO TO TRENDS helps independent artists and creators plan a TikTok campaign
from a song or video link.

When you're launching a single, video ideas might be in your saved TikToks,
creator quotes in your inbox and costs in a spreadsheet. Here, one editable
brief connects all five tools. You can compare creators within your budget,
add a collaboration to your calendar and turn the script into a 15-second video.

## Try it with a song

1. Paste a full Spotify, Apple Music, SoundCloud or YouTube link. The AI
   suggests a first post, markets to test and a budget.
2. Type “Set my budget to €500 and keep 20% in reserve” in the chat.
3. Open **Budget** to compare two ways to spend the remaining €400.
   **Organic first** allocates €260 to creators and €140 to production.
   **Balanced** sets aside €200 for creators, €80 for ads, €80 for production
   and €40 for promotion pages.

Select **skip the brief** to preview the board without a link or an account.
Sign in with Google to save a project, upload an MP3 or WAV file, or start
from a TikTok link. The app shows the credit cost before each paid search.

## Campaign tools

| Tool | What you can do |
| --- | --- |
| **Creators** | Review recent TikToks and audience data, shortlist creators and draft invitations. |
| **Content plan** | Plan 7, 14 or 30 days of posts. Edit each script, caption and publishing date. |
| **Budget** | Compare creator quotes, allocate funds and track actual expenses. |
| **Video** | Turn a script into three scenes, choose the audio and export a vertical MP4. |
| **Marketing** | Explore TikTok trends, draft pitches and track clicks on listening links by channel. |

## How it works

Claude or a local model running through Ollama drafts the brief from the
link's metadata. Saved TikTok captions can inform new scripts. Whisper
transcribes lyrics and LTX-Video generates clips.

The budget planner calculates costs from the amounts you enter. You send
invitations, publish TikTok videos and buy ads outside the app.

**Web stack** · React, TypeScript, Django and PostgreSQL
