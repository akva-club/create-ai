# Video worker

The site has no GPU, so scene clips and link soundtracks are produced on a Windows PC
with an NVIDIA card. The worker polls the site over HTTPS, so the PC needs no open ports.

- **SOUNDTRACK** jobs: yt-dlp downloads the song from the project link, ffmpeg converts the
  first 10 minutes to a 192 kbps MP3, and the site stores it as the project's audio.
- **CLIP** jobs: LTX-Video 0.9.8 distilled renders a 512x896 clip of 97 frames at 24 fps
  (about 4 s) from the scene's video prompt through the local ComfyUI API. When all three
  scenes of a template have a clip, the MP4 render plays them behind the text.

## Setup

1. ComfyUI portable in `H:\LTX-Video-ComfyUI\ComfyUI_windows_portable`, with
   `ComfyUI\extra_model_paths.yaml` pointing at the models:

   ```yaml
   ltx:
     base_path: H:/LTX-Video-ComfyUI/models
     checkpoints: checkpoints
     text_encoders: text_encoders
   ```

   Models: `ltxv-13b-0.9.8-distilled-fp8.safetensors` and
   `ltxv-2b-0.9.8-distilled-fp8.safetensors` in `checkpoints`,
   `t5xxl_fp8_e4m3fn_scaled.safetensors` in `text_encoders`.
2. yt-dlp and ffmpeg on PATH, or their full paths in `.env`.
3. Copy `.env.example` to `.env` and set `VIDEO_WORKER_TOKEN` to the value of
   `VIDEO_WORKER_TOKEN` in the server `.env`. Generate one with
   `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
4. Run `start.bat`. Set `COMFYUI_HOME` first if ComfyUI is installed elsewhere.

## Switching between 13B and 2B

Set `LTX_CHECKPOINT` in `.env` to `ltxv-2b-0.9.8-distilled-fp8.safetensors` and restart
`start.bat`. The 2B model is several times faster and needs less memory, at lower quality.
The model name is stored with each clip.

## Behaviour

- A job that stays RUNNING for 30 minutes goes back to the queue, so a crashed PC does not
  block it forever.
- Errors (download refused, ComfyUI not running, out of memory) are sent to the site and
  shown next to the scene or the soundtrack.
