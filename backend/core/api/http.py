import json
from collections.abc import Sequence

from django.core.exceptions import RequestDataTooBig
from django.http import HttpRequest, JsonResponse

from backend.core.common.types import JsonObject
from backend.core.errors import DomainError


def private_json(payload: JsonObject, status: int = 200) -> JsonResponse:
    """Prevent browsers and shared caches from storing private responses."""
    return JsonResponse(payload, status=status, headers={"Cache-Control": "private,no-store"})


def http_error(code: str, message: str, status: int) -> JsonResponse:
    """Expose only the public error code and message to the caller."""
    return private_json({"code": code, "message": message}, status)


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
    """Reject an invalid CSRF request without disclosing the verification details."""
    return http_error("CSRF_FAILED", "CSRF verification failed.", 403)


def not_found(request: HttpRequest, exception: Exception) -> JsonResponse:
    """Return a uniform error for unknown routes."""
    return http_error("NOT_FOUND", "Resource not found.", 404)


def server_error(request: HttpRequest) -> JsonResponse:
    """Keep internal exceptions out of the public error response."""
    return http_error("INTERNAL_ERROR", "Internal server error.", 500)
