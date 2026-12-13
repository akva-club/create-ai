from django.http import FileResponse, HttpRequest, HttpResponse

from backend.core.api.http import http_error, method_error
from backend.core.application import video_jobs, video_renders
from backend.core.common.types import Identifier
from backend.core.errors import DomainError
from backend.core.sessions.decorators import authenticated_http


@authenticated_http
def render_file(request: HttpRequest, render_id: Identifier) -> HttpResponse:
    """Serve the MP4 of a ready render of an owned project with private caching."""
    if request.method != "GET":
        return method_error(["GET"])
    try:
        render, path = video_renders().file(request.user, render_id)
        stream = path.open("rb")
    except DomainError as error:
        return http_error(error.code, error.message, 404)
    except FileNotFoundError:
        return http_error("NOT_FOUND", "The video is unavailable.", 404)
    response = FileResponse(stream, content_type="video/mp4", filename=f"{render.pk}.mp4")
    response["Cache-Control"] = "private,no-store"
    return response


@authenticated_http
def clip_file(request: HttpRequest, job_id: Identifier) -> HttpResponse:
    """Serve a ready scene clip of an owned project with private caching."""
    if request.method != "GET":
        return method_error(["GET"])
    try:
        stream = video_jobs().clip_file(request.user, job_id).open("rb")
    except DomainError as error:
        return http_error(error.code, error.message, 404)
    except FileNotFoundError:
        return http_error("NOT_FOUND", "The clip is unavailable.", 404)
    response = FileResponse(stream, content_type="video/mp4")
    response["Cache-Control"] = "private,no-store"
    return response
