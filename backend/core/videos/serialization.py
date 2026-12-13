from backend.core.api.serialization import public, stamp
from backend.core.common.types import JsonObject
from backend.core.videos.jobs import JobKind, JobStatus
from backend.core.videos.models import VideoJob, VideoRender, VideoTemplate
from backend.core.videos.renders import file_url


def template_payload(template: VideoTemplate) -> JsonObject:
    """Serialize saved template metadata and allowlisted content."""
    return public(
        "VideoTemplate",
        {
            **stamp(template),
            "briefRevisionId": str(template.brief_id),
            "generationMode": template.generation_mode,
            "model": template.model,
            "error": template.error,
            "data": template.data,
        },
    )


def render_payload(render: VideoRender) -> JsonObject:
    """Expose stored render metadata and the download path of a ready file, never disk paths."""
    return public(
        "VideoRender",
        {
            **stamp(render),
            "templateId": str(render.template_id),
            "status": render.status,
            "config": render.config,
            "error": render.error,
            "filename": render.upload.filename,
            "uploadId": str(render.upload_id),
            "audioDuration": render.upload.duration,
            "fileUrl": file_url(render),
        },
    )


def job_payload(job: VideoJob) -> JsonObject:
    """Serialize a worker job with the link to its clip or the soundtrack it produced."""
    ready = job.status == JobStatus.READY
    upload = job.upload if ready and job.kind == JobKind.SOUNDTRACK else None
    # A lyrics job names the song it transcribes from the start.
    song_id = job.upload_id if job.kind == JobKind.LYRICS else (upload.pk if upload else None)
    clip = ready and job.kind == JobKind.CLIP and job.file_path is not None
    return public(
        "VideoJob",
        {
            **stamp(job),
            "kind": job.kind,
            "templateId": str(job.template_id) if job.template_id else None,
            "scene": job.scene,
            "prompt": job.prompt,
            "status": job.status,
            "error": job.error,
            "model": job.model,
            "finishedAt": job.finished_at.isoformat() if job.finished_at else None,
            "fileUrl": f"/api/videos/clips/{job.pk}/file" if clip else None,
            "uploadId": str(song_id) if song_id else None,
            "filename": upload.filename if upload else None,
            "audioDuration": upload.duration if upload else None,
            "startSeconds": job.start_seconds,
            "lyrics": job.lyrics,
        },
    )
