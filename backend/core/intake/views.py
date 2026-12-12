"""CSRF-protected task analysis for the public home input."""

from django.http import HttpRequest, JsonResponse
from pydantic import ValidationError

from backend.core.api.http import http_error, method_error, read_json
from backend.core.application import intake_service
from backend.core.errors import DomainError
from backend.core.intake.contracts import IntakeRequest


def analyze(request: HttpRequest) -> JsonResponse:
    """Validate bounded input and return an attributed analysis without creating product data."""
    if request.method != "POST":
        return method_error(["POST"])
    try:
        try:
            payload = IntakeRequest.model_validate(read_json(request))
        except ValidationError:
            raise DomainError(
                "VALIDATION_ERROR",
                "Use alternating messages ending with user; limit 15 messages and 8000 characters.",
            ) from None
        result = intake_service().analyze(payload)
    except DomainError as error:
        status = 400 if error.code in {"VALIDATION_ERROR", "UNSUPPORTED_SOURCE"} else 503
        return http_error(error.code, error.message, status)
    response = JsonResponse(result.model_dump(mode="json", by_alias=True))
    response["Cache-Control"] = "private,no-store"
    return response
