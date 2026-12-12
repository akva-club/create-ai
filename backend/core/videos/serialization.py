from backend.core.api.serialization import public, stamp
from backend.core.common.types import JsonObject
from backend.core.videos.models import VideoRender, VideoTemplate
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
