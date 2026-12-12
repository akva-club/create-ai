import logging
from pathlib import Path

from django.conf import settings
from django.core.exceptions import RequestDataTooBig, TooManyFilesSent
from django.db import transaction
from django.http import FileResponse, HttpRequest, HttpResponse, JsonResponse
from django.http.multipartparser import MultiPartParserError

from backend.core.api.http import http_error, method_error
from backend.core.application import audio_storage
from backend.core.common.types import Identifier
from backend.core.errors import DomainError
from backend.core.sessions.decorators import authenticated_http

logger = logging.getLogger(__name__)


@transaction.non_atomic_requests
@authenticated_http
def upload_audio(request: HttpRequest) -> HttpResponse:
    """Validate an authenticated multipart upload and return stored audio metadata."""
    if request.method != "POST":
        return method_error(["POST"])
    if request.content_type != "multipart/form-data":
        return http_error("VALIDATION_ERROR", "Use multipart/form-data with one file field.", 400)
    try:
        if set(request.FILES) != {"file"} or len(request.FILES.getlist("file")) != 1:
            return http_error("VALIDATION_ERROR", "Expected exactly one file field.", 400)
        upload = audio_storage(Path(settings.MEDIA_ROOT)).store(request.user, request.FILES["file"])
    except DomainError as error:
        if error.code == "STORAGE_ERROR":
            logger.exception("Audio upload could not be stored")
            return http_error("INTERNAL_ERROR", "The audio file could not be stored.", 500)
        return http_error(error.code, error.message, 401 if error.code == "AUTH_REQUIRED" else 400)
    except (MultiPartParserError, RequestDataTooBig, TooManyFilesSent):
        return http_error("VALIDATION_ERROR", "Invalid multipart upload.", 400)

    response = JsonResponse(
        {
            "uploadId": str(upload.id),
            "filename": upload.filename,
            "duration": upload.duration,
            "tags": upload.tags,
        }
    )
    response["Cache-Control"] = "private,no-store"
    return response


upload_audio.audio_upload = True


@authenticated_http
def upload_audio_file(request: HttpRequest, upload_id: Identifier) -> HttpResponse:
    """Serve an owned audio file with private caching and a validated storage path."""
    if request.method != "GET":
        return method_error(["GET"])
    try:
        upload, path, content_type = audio_storage(Path(settings.MEDIA_ROOT)).resource(
            request.user, upload_id
        )
        stream = path.open("rb")
    except DomainError as error:
        return http_error(
            error.code, error.message, 400 if error.code == "VALIDATION_ERROR" else 404
        )
    except FileNotFoundError:
        return http_error("NOT_FOUND", "The audio file is unavailable.", 404)
    response = FileResponse(stream, content_type=content_type, filename=upload.filename)
    response["Cache-Control"] = "private,no-store"
    return response
