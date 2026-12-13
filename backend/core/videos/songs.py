"""Server-side song processing with ffmpeg: MP3 conversion and finding the chorus."""

import math
import re
import subprocess
from pathlib import Path

from backend.core.errors import DomainError

MAX_SONG_SECONDS = 600
MP3_BITRATE = "192k"
ANALYSIS_SAMPLE_RATE = 8000
SILENCE_DB = -120.0
RMS_LINE = re.compile(r"lavfi\.astats\.Overall\.RMS_level=(\S+)")


def loudest_start(levels: list[float], window: int) -> float:
    """Return the start second of the loudest ``window`` seconds by mean signal power.

    ``levels`` holds one RMS level in dB per second. A song no longer than the window
    starts at 0.
    """
    if len(levels) <= window:
        return 0.0
    power = [10 ** (level / 10) for level in levels]
    current = sum(power[:window])
    best_start, best = 0, current
    for start in range(1, len(power) - window + 1):
        current += power[start + window - 1] - power[start - 1]
        if current > best:
            best_start, best = start, current
    return float(best_start)


class SongProcessor:
    """Convert downloaded songs and measure them with a bounded ffmpeg process."""

    def __init__(self, ffmpeg: str, timeout_seconds: float) -> None:
        """Bind the ffmpeg executable and the time limit of one ffmpeg run."""
        self.ffmpeg = ffmpeg
        self.timeout_seconds = timeout_seconds

    def to_mp3(self, source: Path, target: Path) -> None:
        """Write the first ten minutes of any audio or video file to ``target`` as MP3.

        Raises VALIDATION_ERROR when ffmpeg cannot read the file and CONFIGURATION_ERROR
        when ffmpeg is missing.
        """
        self._run(
            [
                "-i",
                str(source),
                "-vn",
                "-t",
                str(MAX_SONG_SECONDS),
                "-c:a",
                "libmp3lame",
                "-b:a",
                MP3_BITRATE,
                "-y",
                str(target),
            ],
            "The downloaded song could not be converted to MP3.",
        )

    def chorus_start(self, audio: Path, window: int) -> float:
        """Return where the loudest ``window`` seconds of the song begin, in seconds.

        The loudest stretch of a pop song is almost always its chorus. Raises
        VALIDATION_ERROR when ffmpeg cannot measure the file.
        """
        graph = (
            f"aresample={ANALYSIS_SAMPLE_RATE},asetnsamples=n={ANALYSIS_SAMPLE_RATE}:p=0,"
            "astats=metadata=1:reset=1:measure_overall=RMS_level:measure_perchannel=none,"
            "ametadata=mode=print:key=lavfi.astats.Overall.RMS_level:file=-"
        )
        output = self._run(
            ["-i", str(audio), "-vn", "-ac", "1", "-af", graph, "-f", "null", "-"],
            "The song could not be measured.",
        )
        levels = []
        for value in RMS_LINE.findall(output):
            level = float(value) if value not in {"-inf", "inf", "nan"} else SILENCE_DB
            levels.append(level if math.isfinite(level) else SILENCE_DB)
        return loudest_start(levels, window)

    def _run(self, arguments: list[str], failure: str) -> str:
        """Run ffmpeg quietly and return its standard output.

        Raises CONFIGURATION_ERROR when ffmpeg is missing and VALIDATION_ERROR with
        ``failure`` when it exits with an error or runs out of time.
        """
        try:
            result = subprocess.run(
                [self.ffmpeg, "-v", "error", "-nostdin", *arguments],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.timeout_seconds,
                check=False,
            )
        except FileNotFoundError as error:
            raise DomainError("CONFIGURATION_ERROR", "ffmpeg is not installed.") from error
        except subprocess.TimeoutExpired as error:
            raise DomainError("VALIDATION_ERROR", failure) from error
        if result.returncode != 0:
            raise DomainError("VALIDATION_ERROR", failure)
        return result.stdout
