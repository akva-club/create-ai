"""Card videos rendered by ffmpeg: palette background, scene text, waveform and track footer."""

import logging
import math
import shutil
import subprocess
import tempfile
import textwrap
from dataclasses import dataclass
from pathlib import Path

from backend.core.errors import DomainError
from backend.core.videos.contracts import DURATION_SECONDS, FPS, HEIGHT, SCENES, WIDTH

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Palette:
    """Background and accent colors as ``rrggbb`` hex, the same pairs as the editor preview."""

    background: str
    accent: str


PALETTES = {
    "mint": Palette("0d1e1e", "a3f3c5"),
    "violet": Palette("1b152f", "cfb7ff"),
    "sunset": Palette("2a181e", "ffbe95"),
}


@dataclass(frozen=True)
class CardVideo:
    """Validated content of one card video; ``texts`` holds one entry per scene."""

    texts: tuple[str, ...]
    palette: Palette
    start_seconds: float
    track_title: str
    artist: str


class CardRenderer:
    """Render a 9:16 MP4 card video from scene texts and an audio excerpt with ffmpeg.

    Text reaches ffmpeg only through files in a private working directory, so user copy
    is never parsed as filter syntax.
    """

    SCENE_FONT_SIZE = 80
    SCENE_LINE_CHARS = 20
    FADE_SECONDS = 0.3
    WAVE_HEIGHT = 240
    WAVE_TOP = 1380

    def __init__(self, ffmpeg: str, font: Path, timeout_seconds: float) -> None:
        """Bind the ffmpeg executable, a TrueType font with Cyrillic glyphs and the time limit.

        Raises CONFIGURATION_ERROR for a non-positive timeout; files are checked per render.
        """
        if timeout_seconds <= 0 or not math.isfinite(timeout_seconds):
            raise DomainError("CONFIGURATION_ERROR", "Invalid render timeout.")
        self.ffmpeg = ffmpeg
        self.font = font
        self.timeout_seconds = timeout_seconds

    def render(self, video: CardVideo, audio: Path, output: Path) -> None:
        """Write the MP4 to ``output``, replacing it only after ffmpeg succeeds.

        Raises CONFIGURATION_ERROR when ffmpeg or the font is missing and RENDER_FAILED when
        ffmpeg fails or exceeds the time limit. Temporary files are always removed.
        """
        if len(video.texts) != len(SCENES):
            raise DomainError("VALIDATION_ERROR", f"A card video has {len(SCENES)} scenes.")
        executable = shutil.which(self.ffmpeg)
        if executable is None or not self.font.is_file():
            raise DomainError("CONFIGURATION_ERROR", "Video rendering is not configured.")
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="render-") as directory:
            work = Path(directory)
            shutil.copyfile(self.font, work / "font.ttf")
            for index, text in enumerate(video.texts):
                self._write(work / f"scene{index}.txt", self._wrapped(text))
            self._write(work / "title.txt", video.track_title)
            self._write(work / "artist.txt", video.artist)
            partial = work / "video.mp4"
            self._run([executable, *self.arguments(video, audio, partial)], work)
            shutil.move(partial, output)

    def arguments(self, video: CardVideo, audio: Path, output: Path) -> list[str]:
        """Return ffmpeg arguments that read text, font and output relative to the work dir."""
        palette = video.palette
        return [
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=0x{palette.background}:s={WIDTH}x{HEIGHT}:r={FPS}:d={DURATION_SECONDS}",
            "-ss",
            f"{video.start_seconds:.3f}",
            "-t",
            str(DURATION_SECONDS),
            "-i",
            str(audio),
            "-filter_complex",
            self.filter_graph(palette),
            "-map",
            "[v]",
            "-map",
            "[a]",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "21",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            "-t",
            str(DURATION_SECONDS),
            str(output),
        ]

    def filter_graph(self, palette: Palette) -> str:
        """Compose the audio chain, its waveform and the text layers over the background."""
        end = DURATION_SECONDS
        accent = f"0x{palette.accent}"
        audio = (
            f"[1:a]atrim=0:{end},asetpts=PTS-STARTPTS,afade=t=in:d={self.FADE_SECONDS},"
            f"afade=t=out:st={end - 1}:d=1,asplit[a][wave]"
        )
        red, green, blue = (int(palette.accent[i : i + 2], 16) / 255 for i in (0, 2, 4))
        # The waveform is drawn white and tinted afterwards: showwaves colors do not survive
        # the overlay onto the YUV background unchanged.
        wave = (
            f"[wave]showwaves=s={WIDTH}x{self.WAVE_HEIGHT}:mode=cline:draw=full:rate={FPS}:colors=white,"
            f"format=rgba,colorchannelmixer=rr={red:.3f}:gg={green:.3f}:bb={blue:.3f}:"
            f"aa=0.7[waves]"
        )
        layers = [
            f"[0:v][waves]overlay=0:{self.WAVE_TOP}:eof_action=pass",
            *(
                self._scene_text(index, start, stop, accent)
                for index, (start, stop, _) in enumerate(SCENES)
            ),
            self._footer("title.txt", 52, HEIGHT - 300, accent),
            self._footer("artist.txt", 40, HEIGHT - 230, f"{accent}@0.7"),
        ]
        return f"{audio};{wave};{','.join(layers)}[v]"

    def _scene_text(self, index: int, start: int, stop: int, color: str) -> str:
        """Draw one scene's centered text, fading in and out inside its window."""
        fade = self.FADE_SECONDS
        alpha = (
            f"if(lt(t,{start + fade}),(t-{start})/{fade},"
            f"if(gt(t,{stop - fade}),({stop}-t)/{fade},1))"
        )
        return (
            f"drawtext=fontfile=font.ttf:textfile=scene{index}.txt:"
            f"fontsize={self.SCENE_FONT_SIZE}:fontcolor={color}:line_spacing=0:"
            f"text_align=C:x=(w-text_w)/2:y=(h-text_h)/2-200:"
            f"alpha='{alpha}':enable='between(t,{start},{stop})'"
        )

    @staticmethod
    def _footer(textfile: str, size: int, top: int, color: str) -> str:
        """Draw one footer line, horizontally centered, for the whole video."""
        return (
            f"drawtext=fontfile=font.ttf:textfile={textfile}:fontsize={size}:"
            f"fontcolor={color}:x=(w-text_w)/2:y={top}"
        )

    @staticmethod
    def _write(path: Path, text: str) -> None:
        """Write UTF-8 text with bare line feeds; drawtext would draw a CR as an extra line."""
        path.write_text(text, encoding="utf-8", newline="\n")

    def _wrapped(self, text: str) -> str:
        """Break scene text into short lines; ffmpeg draws them as one centered block."""
        lines = textwrap.wrap(" ".join(text.split()), self.SCENE_LINE_CHARS)
        return "\n".join(lines)

    def _run(self, command: list[str], work: Path) -> None:
        """Run ffmpeg in ``work`` within the time limit; keep its stderr out of public errors."""
        try:
            completed = subprocess.run(
                command,
                cwd=work,
                capture_output=True,
                timeout=self.timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise DomainError("RENDER_FAILED", "Rendering took too long.") from error
        except OSError as error:
            raise DomainError("RENDER_FAILED", "The renderer could not start.") from error
        if completed.returncode != 0:
            logger.error(
                "ffmpeg exited with %s: %s",
                completed.returncode,
                completed.stderr.decode(errors="replace")[-2000:],
            )
            raise DomainError("RENDER_FAILED", "The video could not be rendered.")
