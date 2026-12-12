"""Session-owned, CSRF-protected browser admission and lifecycle HTTP boundaries."""

from uuid import UUID

from django.http import HttpRequest, JsonResponse
from pydantic import ValidationError

from backend.core.api.http import http_error, method_error, read_json
from backend.core.browser.contracts import BrowserControl, BrowserRequest
from backend.core.browser.serialization import present
from backend.core.errors import DomainError
from backend.core.jobs import services


def operations(request: HttpRequest, job_id: UUID | None = None) -> JsonResponse:
    """Create, inspect, or control one owned operation with explicit typed failure responses."""
    allowed = ["GET", "POST"] if job_id else ["POST"]
    if request.method not in allowed:
        return method_error(allowed)
    try:
        if job_id is None:
            job = services.submit(request.user, BrowserRequest.model_validate(read_json(request)))
        elif request.method == "GET":
            job = services.owned(request.user, job_id)
        else:
            job = services.control(
                request.user, job_id, BrowserControl.model_validate(read_json(request))
            )
        response = JsonResponse(present(job), status=202 if job_id is None else 200)
        response["Cache-Control"] = "private,no-store"
        return response
    except ValidationError:
        return http_error("VALIDATION_ERROR", "Invalid browser command or target.", 400)
    except DomainError as error:
        status = {
            "AUTH_REQUIRED": 401,
            "NOT_FOUND": 404,
            "CAPACITY_LIMIT": 429,
            "IDEMPOTENCY_CONFLICT": 409,
            "STALE_SESSION": 409,
        }.get(error.code, 400)
        response = http_error(error.code, error.message, status)
        if status == 429:
            response["Retry-After"] = "10"
        return response
