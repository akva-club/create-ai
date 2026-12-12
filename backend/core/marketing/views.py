"""Private marketing endpoint with the application's session and CSRF middleware."""

from uuid import UUID

from django.http import HttpRequest, JsonResponse
from pydantic import ValidationError

from backend.core.api.http import http_error, method_error, read_json
from backend.core.application import copy_generator, provider_gateway
from backend.core.common.validation import identifier
from backend.core.errors import DomainError
from backend.core.marketing.contracts import parse_action
from backend.core.marketing.services import apply_action, progress, workspace
from backend.core.sessions.services import authenticated


def marketing(request: HttpRequest, project_id: UUID, brief_id: UUID) -> JsonResponse:
    """Load one workspace or perform one validated action and return updated state."""
    if request.method not in {"GET", "POST"}:
        return method_error(["GET", "POST"])
    try:
        authenticated(request.user)
        if request.method == "POST":
            try:
                action = parse_action.validate_python(read_json(request))
            except ValidationError:
                return http_error("VALIDATION_ERROR", "Check the marketing fields and limits.", 400)
            apply_action(
                request.user, project_id, brief_id, action, copy_generator, provider_gateway
            )
        watch = request.GET.get("watch") if request.method == "GET" else None
        response = JsonResponse(
            progress(request.user, project_id, brief_id, identifier(watch))
            if watch is not None
            else workspace(request.user, project_id, brief_id)
        )
        response["Cache-Control"] = "private,no-store"
        return response
    except DomainError as error:
        status = {
            "AUTH_REQUIRED": 401,
            "OPERATION_IN_PROGRESS": 409,
            "STALE_BRIEF": 409,
            "INVALID_TREND": 409,
            "IDEMPOTENCY_CONFLICT": 409,
            "CAPACITY_LIMIT": 429,
            "QUOTA_EXCEEDED": 429,
            "RATE_LIMITED": 429,
            "PROVIDER_NOT_CONFIGURED": 503,
            "SCHEMA_CHANGED": 502,
            "UPSTREAM_UNAVAILABLE": 502,
            "UPSTREAM_TIMEOUT": 504,
            "LLM_UNAVAILABLE": 503,
            "CONFIGURATION_ERROR": 503,
            "INVALID_STORED_DATA": 500,
        }.get(error.code, 400)
        return http_error(error.code, error.message, status)
