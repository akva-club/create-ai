"""Video PC worker: claims jobs from the site and runs them on this machine.

The PC does only what the server cannot: SOUNDTRACK jobs download the audio track of
the project link with yt-dlp (YouTube blocks server addresses) and send it unchanged;
LYRICS jobs transcribe the song with Whisper; CLIP jobs render a vertical clip with
LTX-Video through the local ComfyUI API. The server converts, measures and matches.
Run it with the ComfyUI portable Python, which has PyTorch and Whisper.

Settings come from the environment, or from a `.env` file next to this script.
"""

import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
IDLE_SECONDS = 10
ERROR_SECONDS = 30
CLIP_TIMEOUT_SECONDS = 25 * 60
MAX_SONG_BYTES = 60 * 1024 * 1024
NO_SPEECH_LIMIT = 0.6
STREAMING_ONLY_HOSTS = ("spotify.com", "music.apple.com")
# The graph needs a negative prompt; the distilled models run at CFG 1 and do not use it.
NEGATIVE_PROMPT = (
    "low quality, worst quality, blurry, jittery, distorted, deformed, watermark, text, "
    "subtitles, logo, static image"
)
# The schedule Lightricks publishes for the 0.9.8 distilled checkpoints: 8 steps, no CFG.
DISTILLED_SIGMAS = "1.0, 0.9937, 0.9875, 0.9812, 0.975, 0.9094, 0.725, 0.4219, 0.0"


def load_settings() -> dict[str, str]:
    """Read `.env` next to this script, then let the environment override it."""
    values: dict[str, str] = {
        "VIDEO_API": "https://tiktok.akva.club",
        "VIDEO_WORKER_TOKEN": "",
        "COMFYUI_URL": "http://127.0.0.1:8188",
        "LTX_CHECKPOINT": "ltxv-2b-0.9.8-distilled-fp8.safetensors",
        "LTX_TEXT_ENCODER": "t5xxl_fp8_e4m3fn_scaled.safetensors",
        "YT_DLP": "yt-dlp",
        "WHISPER_MODEL": "turbo",
    }
    env_file = HERE / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep and not key.strip().startswith("#"):
                values[key.strip()] = value.strip()
    for key in values:
        values[key] = os.environ.get(key, values[key])
    if not values["VIDEO_WORKER_TOKEN"]:
        sys.exit("Set VIDEO_WORKER_TOKEN in infrastructure/video-worker/.env.")
    return values


SETTINGS = load_settings()


class JobError(Exception):
    """A job failed in a way the site should show to the user."""


def log(message: str) -> None:
    """Print a timestamped line."""
    print(time.strftime("%H:%M:%S"), message, flush=True)


def site(
    path: str, *, data: bytes | None = None, headers: dict[str, str] | None = None
) -> tuple[int, bytes]:
    """POST to the site's worker API and return status and body."""
    request = urllib.request.Request(
        SETTINGS["VIDEO_API"].rstrip("/") + "/api/videos/worker/jobs/" + path,
        data=data if data is not None else b"",
        method="POST",
        headers={"Authorization": f"Bearer {SETTINGS['VIDEO_WORKER_TOKEN']}", **(headers or {})},
    )
    try:
        with urllib.request.urlopen(request, timeout=600) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def upload(job_id: str, path: Path, name: str, model: str) -> None:
    """Send a finished file as the raw request body."""
    status, body = site(
        f"{job_id}/result",
        data=path.read_bytes(),
        headers={
            "Content-Type": "application/octet-stream",
            "X-File-Name": urllib.parse.quote(name),
            "X-Model": model,
        },
    )
    if status != 200:
        raise JobError(
            f"The site refused the file ({status}): {body[:300].decode(errors='replace')}"
        )


def report_failure(job_id: str, message: str) -> None:
    """Tell the site the job failed; the message is shown next to the scene or song."""
    site(
        f"{job_id}/failure",
        data=json.dumps({"error": message[:500]}).encode(),
        headers={"Content-Type": "application/json"},
    )


def soundtrack(job: dict, work: Path) -> None:
    """Download only the audio track of the song and send it to the site unchanged.

    The site converts it to MP3, finds the chorus and queues the lyrics job.
    """
    source = job.get("sourceUrl") or ""
    if not source:
        raise JobError("The project has no link to download the song from.")
    host = urllib.parse.urlsplit(source).hostname or ""
    if host.endswith(STREAMING_ONLY_HOSTS):
        # Spotify and Apple Music are DRM-protected; take the first YouTube match instead.
        query = " - ".join(part for part in (job.get("artist"), job.get("title")) if part)
        if not query:
            raise JobError(
                "A Spotify or Apple Music link needs the artist and title to find the song."
            )
        source = f"ytsearch1:{query} official audio"
    download = subprocess.run(
        [
            SETTINGS["YT_DLP"],
            # YouTube needs a JavaScript runtime for some formats; Node is on the PC.
            "--js-runtimes",
            "node",
            "--no-playlist",
            # Audio only: no video stream is downloaded.
            "-f",
            "bestaudio",
            "-o",
            str(work / "%(title).80B.%(ext)s"),
            source,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    files = [p for p in work.iterdir() if p.is_file()]
    if download.returncode != 0 or not files:
        raise JobError(
            "yt-dlp could not download the song: "
            + (download.stderr.strip().splitlines() or ["no output"])[-1]
        )
    song = files[0]
    if song.stat().st_size > MAX_SONG_BYTES:
        raise JobError("The downloaded song is larger than 60 MiB.")
    upload(job["id"], song, song.name, "yt-dlp")


def lyrics(job: dict, work: Path) -> None:
    """Transcribe the song the site sends with Whisper and return timed lines as JSON."""
    import torch  # noqa: PLC0415 - heavy GPU imports load only for lyrics jobs.
    import whisper  # noqa: PLC0415

    song = work / "song.mp3"
    request = urllib.request.Request(
        SETTINGS["VIDEO_API"].rstrip("/") + job["audioPath"],
        data=b"",
        method="POST",
        headers={"Authorization": f"Bearer {SETTINGS['VIDEO_WORKER_TOKEN']}"},
    )
    with urllib.request.urlopen(request, timeout=300) as response, song.open("wb") as out:
        shutil.copyfileobj(response, out)
    model = whisper.load_model(SETTINGS["WHISPER_MODEL"], device="cuda")
    try:
        result = model.transcribe(str(song), condition_on_previous_text=False, fp16=True)
    finally:
        del model
        torch.cuda.empty_cache()
    lines = [
        {"start": round(s["start"], 2), "end": round(s["end"], 2), "text": s["text"].strip()[:200]}
        for s in result["segments"]
        # Whisper invents words over instrumental parts; drop segments it doubts.
        if s["text"].strip() and s["no_speech_prob"] < NO_SPEECH_LIMIT
    ]
    target = work / "lyrics.json"
    target.write_text(json.dumps({"lines": lines}), encoding="utf-8")
    upload(job["id"], target, "lyrics.json", f"whisper-{SETTINGS['WHISPER_MODEL']}")


def comfy(path: str, payload: dict | None = None) -> dict:
    """Call the local ComfyUI API."""
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        SETTINGS["COMFYUI_URL"].rstrip("/") + path,
        data=data,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read() or b"{}")


def ltx_workflow(job: dict, seed: int) -> dict:
    """Build the API-format ComfyUI graph for one LTX-Video text-to-video clip."""
    return {
        "1": {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {"ckpt_name": SETTINGS["LTX_CHECKPOINT"]},
        },
        "2": {
            "class_type": "CLIPLoader",
            "inputs": {"clip_name": SETTINGS["LTX_TEXT_ENCODER"], "type": "ltxv"},
        },
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": job["prompt"], "clip": ["2", 0]}},
        "4": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": NEGATIVE_PROMPT, "clip": ["2", 0]},
        },
        "5": {
            "class_type": "LTXVConditioning",
            "inputs": {"positive": ["3", 0], "negative": ["4", 0], "frame_rate": float(job["fps"])},
        },
        "6": {
            "class_type": "EmptyLTXVLatentVideo",
            "inputs": {
                "width": job["width"],
                "height": job["height"],
                "length": job["frames"],
                "batch_size": 1,
            },
        },
        "7": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}},
        "8": {"class_type": "ManualSigmas", "inputs": {"sigmas": DISTILLED_SIGMAS}},
        "9": {
            "class_type": "SamplerCustom",
            "inputs": {
                "model": ["1", 0],
                "add_noise": True,
                "noise_seed": seed,
                "cfg": 1.0,
                "positive": ["5", 0],
                "negative": ["5", 1],
                "sampler": ["7", 0],
                "sigmas": ["8", 0],
                "latent_image": ["6", 0],
            },
        },
        "10": {"class_type": "VAEDecode", "inputs": {"samples": ["9", 0], "vae": ["1", 2]}},
        "11": {
            "class_type": "CreateVideo",
            "inputs": {"images": ["10", 0], "fps": float(job["fps"])},
        },
        "12": {
            "class_type": "SaveVideo",
            "inputs": {
                "video": ["11", 0],
                "filename_prefix": "akva/clip",
                "format": "mp4",
                "codec": "h264",
            },
        },
    }


def render_clip(job: dict, target: Path) -> None:
    """Queue the LTX graph in ComfyUI, wait for it and download the MP4 to target."""
    try:
        queued = comfy("/prompt", {"prompt": ltx_workflow(job, random.randrange(2**32))})
    except urllib.error.HTTPError as error:
        raise JobError(
            "ComfyUI rejected the workflow: " + error.read()[:300].decode(errors="replace")
        ) from error
    except urllib.error.URLError as error:
        raise JobError("ComfyUI is not running on " + SETTINGS["COMFYUI_URL"]) from error
    prompt_id = queued["prompt_id"]
    deadline = time.monotonic() + CLIP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        time.sleep(3)
        entry = comfy(f"/history/{prompt_id}").get(prompt_id)
        if not entry:
            continue
        status = entry.get("status", {})
        if status.get("status_str") == "error":
            messages = [
                m[1].get("exception_message", "")
                for m in status.get("messages", [])
                if m[0] == "execution_error"
            ]
            raise JobError(
                "LTX-Video failed: " + (" ".join(messages).strip() or "unknown error")[:300]
            )
        for output in entry.get("outputs", {}).values():
            for item in [
                i for values in output.values() if isinstance(values, list) for i in values
            ]:
                if isinstance(item, dict) and str(item.get("filename", "")).endswith(".mp4"):
                    query = urllib.parse.urlencode(
                        {k: item.get(k, "") for k in ("filename", "subfolder", "type")}
                    )
                    with (
                        urllib.request.urlopen(
                            SETTINGS["COMFYUI_URL"].rstrip("/") + "/view?" + query, timeout=120
                        ) as response,
                        target.open("wb") as out,
                    ):
                        shutil.copyfileobj(response, out)
                    return
        if status.get("completed"):
            raise JobError("ComfyUI finished without an MP4.")
    raise JobError("The clip took longer than 25 minutes.")


def clip(job: dict, work: Path) -> None:
    """Render one scene clip and send it to the site."""
    target = work / "clip.mp4"
    started = time.monotonic()
    render_clip(job, target)
    log(f"clip {job['id']} rendered in {time.monotonic() - started:.0f} s")
    model = SETTINGS["LTX_CHECKPOINT"].removesuffix(".safetensors")
    upload(job["id"], target, "clip.mp4", model)


HANDLERS = {"SOUNDTRACK": soundtrack, "LYRICS": lyrics, "CLIP": clip}


def run_once() -> bool:
    """Claim and run one job; return False when the queue is empty."""
    status, body = site("claim")
    if status == 204:
        return False
    if status != 200:
        raise RuntimeError(f"claim failed ({status}): {body[:200].decode(errors='replace')}")
    job = json.loads(body)
    log(f"{job['kind'].lower()} {job['id']}")
    with tempfile.TemporaryDirectory(prefix="akva-video-") as folder:
        try:
            HANDLERS[job["kind"]](job, Path(folder))
            log(f"{job['id']} done")
        except (JobError, subprocess.TimeoutExpired, OSError) as error:
            log(f"{job['id']} failed: {error}")
            report_failure(job["id"], str(error))
    return True


def main() -> None:
    """Poll the site forever."""
    log(f"worker for {SETTINGS['VIDEO_API']} with {SETTINGS['LTX_CHECKPOINT']}")
    while True:
        try:
            if not run_once():
                time.sleep(IDLE_SECONDS)
        except KeyboardInterrupt:
            return
        except Exception as error:  # Network trouble must not stop the worker.
            log(f"error: {error}")
            time.sleep(ERROR_SECONDS)


if __name__ == "__main__":
    main()
