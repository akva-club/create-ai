"""The GPU worker's HTTP boundary: claim a job, return its file or report a failure."""

import hmac
import json
from collections.abc import Callable
from functools import wraps
from urllib.parse import unquote

from django.conf import settings
from django.http import FileResponse, HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from backend.core.api.http import http_error, method_error
from backend.core.application import video_jobs
from backend.core.common.types import Identifier
from backend.core.errors import DomainError
from backend.core.videos.jobs import VideoJobs, WorkerFile


def worker_http(
    view: Callable[..., HttpResponse],
) -> Callable[..., HttpResponse]:
    """Accept only POST requests that carry the configured worker token.

    The worker authenticates with a bearer token instead of a browser session, so these
    views are exempt from CSRF; without a configured token they refuse every request.
    """

    @csrf_exempt
    @wraps(view)
    def wrapped(request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        """Check method and token before running the view."""
        if request.method != "POST":
            return method_error(["POST"])
        expected = settings.VIDEO_WORKER_TOKEN
        if not expected:
            return http_error("CONFIGURATION_ERROR", "The video worker is not configured.", 503)
        given = request.headers.get("Authorization", "").removeprefix("Bearer ")
        if not hmac.compare_digest(given.encode(), expected.encode()):
            return http_error("AUTH_REQUIRED", "A valid worker token is required.", 401)
        return view(request, *args, **kwargs)

    return wrapped


@worker_http
def claim_job(request: HttpRequest) -> HttpResponse:
    """Return the next job for the worker, or 204 when the queue is empty."""
    job = video_jobs().claim()
    if job is None:
        return HttpResponse(status=204)
    return JsonResponse(VideoJobs.instructions(job))


@worker_http
def job_result(request: HttpRequest, job_id: Identifier) -> HttpResponse:
    """Store the streamed result file of a running job."""
    length = request.headers.get("Content-Length", "")
    if not length.isdigit():
        return http_error("VALIDATION_ERROR", "A Content-Length header is required.", 411)
    result = WorkerFile(
        name=unquote(request.headers.get("X-File-Name", "result")),
        size=int(length),
        stream=request,
    )
    try:
        job = video_jobs().complete(job_id, result, request.headers.get("X-Model", ""))
    except DomainError as error:
        status = 404 if error.code == "NOT_FOUND" else 400
        if error.code == "STORAGE_ERROR":
            status = 500
        return http_error(error.code, error.message, status)
    return JsonResponse({"id": str(job.pk), "status": job.status})


@worker_http
def job_audio(request: HttpRequest, job_id: Identifier) -> HttpResponse:
    """Send the song of a running lyrics job to the worker."""
    try:
        path = video_jobs().lyrics_audio(job_id)
    except DomainError as error:
        return http_error(error.code, error.message, 404)
    return FileResponse(path.open("rb"), content_type="audio/mpeg")


@worker_http
def job_failure(request: HttpRequest, job_id: Identifier) -> HttpResponse:
    """Record the worker's error message for a running job."""
    try:
        body = json.loads(request.body or b"{}")
        message = body.get("error") if isinstance(body, dict) else None
        if not isinstance(message, str):
            return http_error("VALIDATION_ERROR", 'Send {"error": "..."}.', 400)
        job = video_jobs().fail(job_id, message)
    except json.JSONDecodeError:
        return http_error("VALIDATION_ERROR", "The body must be JSON.", 400)
    except DomainError as error:
        return http_error(error.code, error.message, 404)
    return JsonResponse({"id": str(job.pk), "status": job.status})
