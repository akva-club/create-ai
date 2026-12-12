import json
from collections.abc import Sequence

from django.core.exceptions import RequestDataTooBig
from django.http import HttpRequest, JsonResponse

from backend.core.common.types import JsonObject
from backend.core.errors import DomainError


def http_error(code: str, message: str, status: int) -> JsonResponse:
    """Build a non-cacheable public error response without internal details."""
    response = JsonResponse({"code": code, "message": message}, status=status)
    response["Cache-Control"] = "private,no-store"
    return response


def method_error(allowed: Sequence[str]) -> JsonResponse:
    """Report an unsupported HTTP method and advertise accepted methods."""
    response = http_error("METHOD_NOT_ALLOWED", "Method not allowed.", 405)
    response["Allow"] = ", ".join(allowed)
    return response


def read_json(request: HttpRequest) -> JsonObject:
    """Require a JSON object request and reject invalid or oversized bodies."""
    if request.content_type != "application/json":
        raise DomainError("VALIDATION_ERROR", "Use Content-Type application/json.")
    try:
        payload = json.loads(request.body)
    except (ValueError, RequestDataTooBig):
        raise DomainError("VALIDATION_ERROR", "Invalid JSON request body.") from None
    if not isinstance(payload, dict):
        raise DomainError("VALIDATION_ERROR", "Expected a JSON object.")
    return payload


def csrf_failure(request: HttpRequest, reason: str = "") -> JsonResponse:
    """Csrf failure."""
    return JsonResponse({"code": "CSRF_FAILED", "message": "CSRF verification failed."}, status=403)


def not_found(request: HttpRequest, exception: Exception) -> JsonResponse:
    """Not found."""
    return JsonResponse({"code": "NOT_FOUND", "message": "Resource not found."}, status=404)


def server_error(request: HttpRequest) -> JsonResponse:
    """Server error."""
    return JsonResponse({"code": "INTERNAL_ERROR", "message": "Internal server error."}, status=500)
