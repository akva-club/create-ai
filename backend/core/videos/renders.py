"""Card video renders of a template with an owned audio excerpt, stored under the media root."""

import math
from dataclasses import dataclass
from pathlib import Path

from django.utils import timezone

from backend.core.common.operations import operation
from backend.core.common.types import Actor, Identifier, JsonObject
from backend.core.common.validation import identifier, invalid
from backend.core.errors import DomainError
from backend.core.projects.services import owned
from backend.core.sessions.services import authenticated
from backend.core.uploads.services import AudioStorage
from backend.core.videos.contracts import (
    DURATION_SECONDS,
    FPS,
    HEIGHT,
    MAX_SCENE_CHARS,
    SCENES,
    WIDTH,
)
from backend.core.videos.jobs import VideoJobs, latest_clips
from backend.core.videos.models import VideoRender, VideoTemplate
from backend.core.videos.rendering import PALETTES, CardRenderer, CardVideo

MAX_START_SECONDS = 3600.0
# Audio durations come from container headers; tolerate their rounding at the clip end.
DURATION_TOLERANCE_SECONDS = 0.02


class RenderStatus:
    """Lifecycle of a render record."""

    RENDERING = "RENDERING"
    READY = "READY"
    FAILED = "FAILED"


@dataclass(frozen=True)
class RenderRequest:
    """Validated editor input of one render."""

    texts: tuple[str, ...]
    start_seconds: float
    palette: str

    @classmethod
    def validated(cls, texts: object, start_seconds: object, palette: object) -> "RenderRequest":
        """Validate scene texts, the clip offset and the palette name.

        Raises VALIDATION_ERROR for a wrong scene count, empty or long text, a negative or
        non-finite offset, or an unknown palette.
        """
        if (
            not isinstance(texts, list)
            or len(texts) != len(SCENES)
            or any(not isinstance(text, str) for text in texts)
        ):
            invalid(f"A render needs exactly {len(SCENES)} scene texts.")
        cleaned = tuple(" ".join(text.split()) for text in texts)
        if any(not text or len(text) > MAX_SCENE_CHARS for text in cleaned):
            invalid(f"Every scene needs text of at most {MAX_SCENE_CHARS} characters.")
        if (
            isinstance(start_seconds, bool)
            or not isinstance(start_seconds, int | float)
            or not math.isfinite(start_seconds)
            or not 0 <= start_seconds <= MAX_START_SECONDS
        ):
            invalid("The clip offset must be between 0 and 3600 seconds.")
        if not isinstance(palette, str) or palette not in PALETTES:
            invalid(f"The palette must be one of: {', '.join(PALETTES)}.")
        return cls(cleaned, float(start_seconds), palette)


class VideoRenders:
    """Render card videos synchronously under the project lock and serve finished files.

    A template whose every scene has a ready clip renders over those clips; otherwise
    the palette is the background.
    """

    def __init__(
        self, renderer: CardRenderer, audio: AudioStorage, jobs: VideoJobs, root: Path
    ) -> None:
        """Bind the renderer, audio storage, clip queue and the media root of the renders."""
        self.renderer = renderer
        self.audio = audio
        self.jobs = jobs
        self.root = root.resolve()

    def render(
        self,
        user: Actor,
        project_id: Identifier,
        template_id: Identifier,
        upload_id: Identifier,
        request: RenderRequest,
    ) -> VideoRender:
        """Render a template with an owned audio excerpt and record the outcome.

        The render record is saved as RENDERING first and finishes as READY or FAILED.
        Raises VALIDATION_ERROR for a foreign template or a short audio file,
        NOT_FOUND for unavailable audio, OPERATION_IN_PROGRESS while another project
        operation runs, and the renderer's error after recording it on the render.
        """
        project = owned(user, project_id)
        template = VideoTemplate.objects.filter(pk=identifier(template_id), project=project).first()
        if template is None:
            invalid("The video template is unavailable.")
        upload, audio, _ = self.audio.resource(user, upload_id)
        end = request.start_seconds + DURATION_SECONDS
        if upload.duration is not None and upload.duration + DURATION_TOLERANCE_SECONDS < end:
            invalid(
                f"The audio is {upload.duration:.1f} s; a {DURATION_SECONDS} s clip from "
                f"{request.start_seconds:g} s needs {end:.1f} s."
            )
        clips = latest_clips(template)
        if len(clips) == len(SCENES):
            scene_clips = [clips[index] for index in range(len(SCENES))]
            backgrounds = tuple(self.jobs.contained(str(clip.file_path)) for clip in scene_clips)
            clip_ids: list[str] = [str(clip.pk) for clip in scene_clips]
        else:
            backgrounds = ()
            clip_ids = []
        config: JsonObject = {
            "texts": list(request.texts),
            "palette": request.palette,
            "startSeconds": request.start_seconds,
            "durationSeconds": DURATION_SECONDS,
            "width": WIDTH,
            "height": HEIGHT,
            "fps": FPS,
            "trackTitle": project.title,
            "artist": project.artist,
            "clipIds": clip_ids,
        }
        video = CardVideo(
            texts=request.texts,
            palette=PALETTES[request.palette],
            start_seconds=request.start_seconds,
            track_title=project.title,
            artist=project.artist,
            backgrounds=backgrounds,
        )
        with operation(project):
            render = VideoRender.objects.create(
                project=project,
                template=template,
                upload=upload,
                status=RenderStatus.RENDERING,
                config=config,
            )
            relative = Path("renders") / f"{render.pk}.mp4"
            try:
                self.renderer.render(video, audio, self.root / relative)
            except DomainError as error:
                self._finish(render, RenderStatus.FAILED, error=error.message)
                raise
            self._finish(render, RenderStatus.READY, file_path=relative.as_posix())
            return render

    def file(self, user: Actor, render_id: Identifier) -> tuple[VideoRender, Path]:
        """Resolve a ready render of an owned project to its MP4 inside the media root.

        Raises NOT_FOUND for a foreign, unfinished or missing render.
        """
        authenticated(user)
        render = VideoRender.objects.filter(
            pk=identifier(render_id), project__owner=user, status=RenderStatus.READY
        ).first()
        if render is None or render.file_path is None:
            raise DomainError("NOT_FOUND", "The video is unavailable.")
        path = (self.root / render.file_path).resolve()
        if not path.is_relative_to(self.root) or not path.is_file():
            raise DomainError("NOT_FOUND", "The video is unavailable.")
        return render, path

    @staticmethod
    def _finish(
        render: VideoRender, status: str, *, file_path: str | None = None, error: str = ""
    ) -> None:
        """Record the final status, file and error of a render."""
        render.status = status
        render.file_path = file_path
        render.error = error
        render.finished_at = timezone.now()
        render.save(update_fields=["status", "file_path", "error", "finished_at"])


def file_url(render: VideoRender) -> str | None:
    """Return the download path of a ready render, or None while it has no file."""
    if render.status != RenderStatus.READY or render.file_path is None:
        return None
    return f"/api/videos/renders/{render.pk}/file"
