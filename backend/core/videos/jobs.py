"""Work for the GPU worker on the artist's PC: soundtrack downloads and scene clips."""

import json
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Protocol

from django.db import transaction
from django.utils import timezone
from pydantic import ValidationError

from backend.core.common.types import Actor, Identifier, JsonObject
from backend.core.common.validation import identifier, invalid
from backend.core.errors import DomainError
from backend.core.projects.models import Project
from backend.core.projects.services import owned
from backend.core.sessions.services import authenticated
from backend.core.uploads.models import Upload
from backend.core.uploads.services import AudioStorage
from backend.core.videos.contracts import (
    CLIP_FPS,
    CLIP_FRAMES,
    CLIP_HEIGHT,
    CLIP_WIDTH,
    DURATION_SECONDS,
    MAX_VISUAL_PROMPT_CHARS,
    SCENES,
    LyricsResult,
)
from backend.core.videos.models import VideoJob, VideoTemplate
from backend.core.videos.songs import SongProcessor

MAX_CLIP_BYTES = 60 * 1024 * 1024
# The worker sends the song as downloaded (audio only); the server converts it to MP3.
MAX_SONG_BYTES = 60 * 1024 * 1024
MAX_LYRICS_BYTES = 512 * 1024
# A claimed job without a result after this long is treated as abandoned by its worker.
CLAIM_TIMEOUT = timedelta(minutes=30)
CHUNK_BYTES = 64 * 1024


class JobKind:
    """What a job asks the worker to produce."""

    SOUNDTRACK = "SOUNDTRACK"
    LYRICS = "LYRICS"
    CLIP = "CLIP"


class JobStatus:
    """Lifecycle of a job; QUEUED and RUNNING are pending."""

    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    READY = "READY"
    FAILED = "FAILED"
    PENDING = (QUEUED, RUNNING)


class Readable(Protocol):
    """A byte stream read in bounded chunks, such as a request body."""

    def read(self, size: int) -> bytes:
        """Return at most ``size`` bytes; an empty result ends the stream."""
        ...


@dataclass(frozen=True)
class WorkerFile:
    """A result body streamed by the worker with its declared length and file name."""

    name: str
    size: int | None
    stream: Readable

    def chunks(self, chunk_size: int = CHUNK_BYTES) -> Iterator[bytes]:
        """Yield the body in chunks; the stream is read at most once."""
        while chunk := self.stream.read(chunk_size):
            yield chunk


@dataclass(frozen=True)
class LocalAudio:
    """A converted song on disk, handed to the audio storage like an uploaded file."""

    name: str
    path: Path
    size: int

    def chunks(self, chunk_size: int = CHUNK_BYTES) -> Iterator[bytes]:
        """Yield the file in chunks."""
        with self.path.open("rb") as stream:
            while chunk := stream.read(chunk_size):
                yield chunk


class VideoJobs:
    """Queue, hand out and complete worker jobs; files land under the media root."""

    def __init__(self, audio: AudioStorage, root: Path, songs: SongProcessor) -> None:
        """Bind the audio storage, the media root for clips and the song processor."""
        self.audio = audio
        self.root = root.resolve()
        self.songs = songs

    @staticmethod
    def prepare_song(project: Project) -> VideoJob | None:
        """Start getting the song ready as soon as the project exists.

        A link project gets its audio downloaded first; a stored song (uploaded, or
        downloaded earlier) without lyrics gets a lyrics job. Returns the new job, or None
        when the song is already on its way or ready.
        """
        live = (*JobStatus.PENDING, JobStatus.READY)
        upload_id = project.upload_id
        if project.source_url is not None:
            soundtrack = (
                project.video_jobs.filter(kind=JobKind.SOUNDTRACK, status__in=live)
                .order_by("-created_at")
                .first()
            )
            if soundtrack is None:
                return VideoJob.objects.create(project=project, kind=JobKind.SOUNDTRACK)
            if soundtrack.status != JobStatus.READY:
                return None
            upload_id = soundtrack.upload_id
        if (
            upload_id is None
            or project.video_jobs.filter(
                kind=JobKind.LYRICS, upload_id=upload_id, status__in=live
            ).exists()
        ):
            return None
        return VideoJob.objects.create(project=project, kind=JobKind.LYRICS, upload_id=upload_id)

    def request_soundtrack(self, user: Actor, project_id: Identifier) -> VideoJob:
        """Queue a fresh soundtrack download for an owned link project.

        Raises VALIDATION_ERROR for a project without a link or with a pending download.
        """
        project = owned(user, project_id)
        if project.source_url is None:
            invalid("This project has uploaded audio, not a link to download.")
        if project.video_jobs.filter(
            kind=JobKind.SOUNDTRACK, status__in=JobStatus.PENDING
        ).exists():
            invalid("The soundtrack is already being downloaded.")
        return VideoJob.objects.create(project=project, kind=JobKind.SOUNDTRACK)

    def request_clips(
        self,
        user: Actor,
        project_id: Identifier,
        template_id: Identifier,
        prompts: object,
        scenes: object,
    ) -> list[VideoJob]:
        """Save the edited visual prompts of a template and queue clips for chosen scenes.

        ``prompts`` holds one prompt per scene; ``scenes`` lists the scene indexes to
        regenerate. Pending clips of those scenes are replaced. Raises VALIDATION_ERROR
        for a foreign template, invalid prompts or unknown scenes.
        """
        project = owned(user, project_id)
        if (
            not isinstance(prompts, list)
            or len(prompts) != len(SCENES)
            or any(not isinstance(prompt, str) for prompt in prompts)
        ):
            invalid(f"A template needs exactly {len(SCENES)} visual prompts.")
        cleaned = [" ".join(prompt.split()) for prompt in prompts]
        if any(not prompt or len(prompt) > MAX_VISUAL_PROMPT_CHARS for prompt in cleaned):
            invalid(f"Every visual prompt needs 1 to {MAX_VISUAL_PROMPT_CHARS} characters.")
        if (
            not isinstance(scenes, list)
            or not scenes
            or any(type(scene) is not int or not 0 <= scene < len(SCENES) for scene in scenes)
        ):
            invalid("Choose at least one existing scene.")
        return self.rewrite_scenes(project, template_id, cleaned, sorted(set(scenes)))

    @staticmethod
    def rewrite_scenes(
        project: Project,
        template_id: Identifier,
        prompts: list[str],
        scenes: list[int],
        texts: list[str] | None = None,
        audio: JsonObject | None = None,
    ) -> list[VideoJob]:
        """Save validated prompts (and optionally scene texts and audio) and queue clips.

        Queued clips of the chosen scenes are replaced. ``audio`` records which upload
        and start second the texts were matched to. Raises VALIDATION_ERROR for a
        template outside the project.
        """
        with transaction.atomic():
            template = (
                VideoTemplate.objects.select_for_update()
                .filter(pk=identifier(template_id), project=project)
                .first()
            )
            if template is None:
                invalid("The video template is unavailable.")
            data = template.data
            for index, scene in enumerate(data["scenes"]):
                scene["visualPrompt"] = prompts[index]
                if texts is not None and texts[index]:
                    scene["text"] = texts[index]
            if audio is not None:
                data["audio"] = audio
            template.save(update_fields=["data"])
            VideoJob.objects.filter(
                template=template, scene__in=scenes, status=JobStatus.QUEUED
            ).update(
                status=JobStatus.FAILED,
                error="Replaced by a newer prompt.",
                finished_at=timezone.now(),
            )
            return [
                VideoJob.objects.create(
                    project=project,
                    kind=JobKind.CLIP,
                    template=template,
                    scene=scene,
                    prompt=prompts[scene],
                )
                for scene in scenes
            ]

    def claim(self) -> VideoJob | None:
        """Hand the oldest queued job to the worker, first returning abandoned ones to the queue.

        Returns None when there is no work. The row lock keeps two workers from taking
        the same job.
        """
        now = timezone.now()
        VideoJob.objects.filter(
            status=JobStatus.RUNNING, claimed_at__lt=now - CLAIM_TIMEOUT
        ).update(status=JobStatus.QUEUED, claimed_at=None)
        with transaction.atomic():
            job = (
                VideoJob.objects.select_for_update(skip_locked=True)
                .select_related("project")
                .filter(status=JobStatus.QUEUED)
                .order_by("created_at", "id")
                .first()
            )
            if job is None:
                return None
            job.status = JobStatus.RUNNING
            job.claimed_at = now
            job.save(update_fields=["status", "claimed_at"])
            return job

    @staticmethod
    def instructions(job: VideoJob) -> JsonObject:
        """Return what the worker needs for a claimed job and nothing else."""
        if job.kind == JobKind.SOUNDTRACK:
            return {
                "id": str(job.pk),
                "kind": job.kind,
                "sourceUrl": job.project.source_url,
                "artist": job.project.artist,
                "title": job.project.title,
            }
        if job.kind == JobKind.LYRICS:
            return {
                "id": str(job.pk),
                "kind": job.kind,
                "audioPath": f"/api/videos/worker/jobs/{job.pk}/audio",
            }
        return {
            "id": str(job.pk),
            "kind": job.kind,
            "prompt": job.prompt,
            "width": CLIP_WIDTH,
            "height": CLIP_HEIGHT,
            "frames": CLIP_FRAMES,
            "fps": CLIP_FPS,
        }

    def complete(self, job_id: Identifier, result: WorkerFile, model: str) -> VideoJob:
        """Store a running job's file and mark it READY.

        A soundtrack arrives as downloaded: the server converts it to MP3, stores it as an
        upload of the project owner and queues the lyrics job. A lyrics result is JSON
        lines; the server also finds where the song's chorus starts. A clip must be an MP4
        of at most 60 MiB. Raises NOT_FOUND for a job that is not running and
        VALIDATION_ERROR for an invalid file.
        """
        job = self._running(job_id)
        if job.kind == JobKind.SOUNDTRACK:
            job.upload = self._store_song(job, result)
        elif job.kind == JobKind.LYRICS:
            job.lyrics = self._lyrics(result)
            _, song, _ = self.audio.resource(job.project.owner, job.upload_id)
            job.start_seconds = self.songs.chorus_start(song, DURATION_SECONDS)
        else:
            job.file_path = self._store_clip(job, result)
        job.status = JobStatus.READY
        job.model = model[:200]
        job.error = ""
        job.finished_at = timezone.now()
        with transaction.atomic():
            job.save(
                update_fields=[
                    "upload",
                    "file_path",
                    "start_seconds",
                    "lyrics",
                    "status",
                    "model",
                    "error",
                    "finished_at",
                ]
            )
            if job.kind == JobKind.SOUNDTRACK:
                VideoJob.objects.create(project=job.project, kind=JobKind.LYRICS, upload=job.upload)
        return job

    def lyrics_audio(self, job_id: Identifier) -> Path:
        """Return the song file of a running lyrics job for the worker to transcribe.

        Raises NOT_FOUND for a job that is not a running lyrics job.
        """
        job = self._running(job_id)
        if job.kind != JobKind.LYRICS or job.upload_id is None:
            raise DomainError("NOT_FOUND", "The job is not running.")
        _, path, _ = self.audio.resource(job.project.owner, job.upload_id)
        return path

    @staticmethod
    def song_of(project: Project, upload_id: Identifier | None = None) -> VideoJob | None:
        """Return the newest transcribed song of the project, or of one of its uploads.

        The job carries the timed lyrics and where the chorus starts.
        """
        jobs = project.video_jobs.filter(kind=JobKind.LYRICS, status=JobStatus.READY)
        if upload_id is not None:
            jobs = jobs.filter(upload_id=identifier(upload_id))
        return jobs.order_by("-created_at").first()

    def _store_song(self, job: VideoJob, result: WorkerFile) -> Upload:
        """Convert the downloaded song to MP3 and store it as the project owner's upload."""
        if result.size is not None and result.size > MAX_SONG_BYTES:
            invalid("A downloaded song may be at most 60 MiB.")
        with tempfile.TemporaryDirectory(dir=self.audio.root) as folder:
            source = Path(folder) / "download"
            size = 0
            with source.open("wb") as stream:
                for chunk in result.chunks():
                    size += len(chunk)
                    if size > MAX_SONG_BYTES:
                        invalid("A downloaded song may be at most 60 MiB.")
                    stream.write(chunk)
            if size == 0:
                invalid("The downloaded song is empty.")
            converted = Path(folder) / "song.mp3"
            self.songs.to_mp3(source, converted)
            name = Path(result.name).stem or "song"
            return self.audio.store(
                job.project.owner,
                LocalAudio(f"{name}.mp3", converted, converted.stat().st_size),
            )

    @staticmethod
    def _lyrics(result: WorkerFile) -> list[JsonObject]:
        """Validate the worker's JSON transcript and return its lines in time order."""
        if result.size is not None and result.size > MAX_LYRICS_BYTES:
            invalid("The lyrics are too large.")
        body = bytearray()
        for chunk in result.chunks():
            body.extend(chunk)
            if len(body) > MAX_LYRICS_BYTES:
                invalid("The lyrics are too large.")
        try:
            lyrics = LyricsResult.model_validate(json.loads(body))
        except (ValueError, ValidationError) as error:
            raise DomainError("VALIDATION_ERROR", "The lyrics must be valid JSON lines.") from error
        lines = sorted(lyrics.lines, key=lambda line: line.start)
        return [
            {"start": line.start, "end": max(line.end, line.start), "text": line.text.strip()}
            for line in lines
            if line.text.strip()
        ]

    def fail(self, job_id: Identifier, error: str) -> VideoJob:
        """Record why the worker could not finish a running job."""
        job = self._running(job_id)
        job.status = JobStatus.FAILED
        job.error = (error.strip() or "The worker failed without a message.")[:500]
        job.finished_at = timezone.now()
        job.save(update_fields=["status", "error", "finished_at"])
        return job

    def clip_file(self, user: Actor, job_id: Identifier) -> Path:
        """Resolve a ready clip of an owned project inside the media root.

        Raises NOT_FOUND for a foreign, unfinished or missing clip.
        """
        authenticated(user)
        job = VideoJob.objects.filter(
            pk=identifier(job_id),
            project__owner=user,
            kind=JobKind.CLIP,
            status=JobStatus.READY,
        ).first()
        if job is None or job.file_path is None:
            raise DomainError("NOT_FOUND", "The clip is unavailable.")
        return self.contained(job.file_path)

    def contained(self, relative: str) -> Path:
        """Return an existing file below the media root; raise NOT_FOUND otherwise."""
        path = (self.root / relative).resolve()
        if not path.is_relative_to(self.root) or not path.is_file():
            raise DomainError("NOT_FOUND", "The clip is unavailable.")
        return path

    def _running(self, job_id: Identifier) -> VideoJob:
        """Return a job the worker currently holds; raise NOT_FOUND otherwise."""
        job = (
            VideoJob.objects.select_related("project", "project__owner")
            .filter(pk=identifier(job_id), status=JobStatus.RUNNING)
            .first()
        )
        if job is None:
            raise DomainError("NOT_FOUND", "The job is not running.")
        return job

    def _store_clip(self, job: VideoJob, result: WorkerFile) -> str:
        """Write a clip atomically under media/clips and return its relative path."""
        if result.size is not None and result.size > MAX_CLIP_BYTES:
            invalid("A clip may be at most 60 MiB.")
        clips = self.root / "clips"
        clips.mkdir(parents=True, exist_ok=True)
        relative = Path("clips") / f"{job.pk}.mp4"
        size = 0
        with tempfile.NamedTemporaryFile(dir=clips, suffix=".part", delete=False) as stream:
            partial = Path(stream.name)
            try:
                for chunk in result.chunks():
                    if size == 0 and chunk[4:8] != b"ftyp":
                        invalid("A clip must be an MP4 file.")
                    size += len(chunk)
                    if size > MAX_CLIP_BYTES:
                        invalid("A clip may be at most 60 MiB.")
                    stream.write(chunk)
            except DomainError:
                stream.close()
                partial.unlink(missing_ok=True)
                raise
        if size == 0:
            partial.unlink(missing_ok=True)
            invalid("A clip must be an MP4 file.")
        partial.replace(self.root / relative)
        return relative.as_posix()


def latest_clips(template: VideoTemplate) -> dict[int, VideoJob]:
    """Return the newest ready clip per scene of a template."""
    clips: dict[int, VideoJob] = {}
    jobs = template.jobs.filter(kind=JobKind.CLIP, status=JobStatus.READY).order_by("-created_at")
    for job in jobs:
        if job.scene is not None:
            clips.setdefault(job.scene, job)
    return clips
