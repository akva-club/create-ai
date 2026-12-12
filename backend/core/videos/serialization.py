from backend.core.api.serialization import public, stamp
from backend.core.common.types import JsonObject
from backend.core.videos.models import VideoRender, VideoTemplate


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
    """Expose stored render metadata without internal paths or unsupported download URLs."""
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
        },
    )
