# Video worker

The site has no GPU, so a Windows PC with an NVIDIA card runs the AI models. The PC does
only what the server cannot; the server converts, measures and matches everything else.
The worker polls the site over HTTPS, so the PC needs no open ports.

- **SOUNDTRACK**: yt-dlp downloads only the audio track of the project link (YouTube blocks
  server addresses) and sends it unchanged. Spotify and Apple Music links are DRM-protected,
  so the worker takes the first YouTube match for the project's artist and title. The server
  converts the song to MP3, finds its loudest 15 seconds and queues a lyrics job.
- **LYRICS**: Whisper transcribes the song the server sends and returns timed lines. In the
  editor the sung lines appear under each scene; matching puts them on screen and has the
  model write clip prompts that show them.
- **CLIP**: LTX-Video 0.9.8 distilled renders a 512x896 clip of 97 frames at 24 fps (about
  4 s) from the scene's video prompt through the local ComfyUI API. The MP4 render plays
  the three scene clips behind the text.

## Setup

1. ComfyUI portable in `H:\LTX-Video-ComfyUI\ComfyUI_windows_portable`, with
   `ComfyUI\extra_model_paths.yaml` pointing at the models:

   ```yaml
   ltx:
     base_path: H:/LTX-Video-ComfyUI/models
     checkpoints: checkpoints
     text_encoders: text_encoders
   ```

   Models: `ltxv-2b-0.9.8-distilled-fp8.safetensors` and
   `ltxv-13b-0.9.8-distilled-fp8.safetensors` in `checkpoints`,
   `t5xxl_fp8_e4m3fn_scaled.safetensors` in `text_encoders`.
2. Whisper in the ComfyUI Python:
   `python_embeded\python.exe -m pip install openai-whisper`. The first lyrics job
   downloads the `turbo` model (1.5 GB).
3. yt-dlp, ffmpeg and Node.js on PATH (yt-dlp uses Node for YouTube, Whisper uses ffmpeg).
4. Copy `.env.example` to `.env` and set `VIDEO_WORKER_TOKEN` to the value of
   `VIDEO_WORKER_TOKEN` in the server `.env`. Generate one with
   `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
5. Run `start.bat`. Set `COMFYUI_HOME` first if ComfyUI is installed elsewhere.

## Choosing the LTX model

The default 2B model renders a clip in 12-20 s on an RTX 3080 Ti. The 13B model adds
detail at about 60 s per clip: set `LTX_CHECKPOINT` in `.env` to
`ltxv-13b-0.9.8-distilled-fp8.safetensors` and restart `start.bat`. The model name is
stored with each clip.

The distilled models ignore negative prompts, so clip quality depends on the prompt: long,
literal descriptions of motion, subject, setting, camera and light. The site asks the
model for prompts in that form.

## Behaviour

- A job that stays RUNNING for 30 minutes goes back to the queue, so a crashed PC does not
  block it forever.
- Errors (download refused, ComfyUI not running, out of memory) are sent to the site and
  shown next to the scene or the soundtrack.
