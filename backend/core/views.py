import json

from django.core.exceptions import RequestDataTooBig
from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import ensure_csrf_cookie
from strawberry.django.views import GraphQLView

from backend.core.database import database_connected


def method_not_allowed(allowed: str) -> JsonResponse:
    response = JsonResponse(
        {"code": "METHOD_NOT_ALLOWED", "message": "Method not allowed."}, status=405
    )
    response["Allow"] = allowed
    return response


@ensure_csrf_cookie
def health(request: HttpRequest) -> JsonResponse:
    if request.method != "GET":
        return method_not_allowed("GET")
    connected = database_connected()
    response = JsonResponse(
        {
            "status": "OK" if connected else "ERROR",
            "database": "CONNECTED" if connected else "UNAVAILABLE",
        },
        status=200 if connected else 503,
    )
    response["Cache-Control"] = "no-store"
    return response


class BaseGraphQLView(GraphQLView):
    """Public health only in BASE; preserve Django's normal CSRF enforcement."""

    http_method_names = ["post"]

    def dispatch(self, request, *args, **kwargs):
        if request.method != "POST":
            return method_not_allowed("POST")
        if request.content_type != "application/json":
            return JsonResponse(
                {"code": "VALIDATION_ERROR", "message": "Use Content-Type application/json."},
                status=400,
            )
        try:
            payload = json.loads(request.body)
        except (ValueError, UnicodeDecodeError, RequestDataTooBig):
            return JsonResponse(
                {"code": "VALIDATION_ERROR", "message": "Invalid JSON request body."}, status=400
            )
        if (
            not isinstance(payload, dict)
            or not isinstance(payload.get("query"), str)
            or not isinstance(payload.get("variables"), (dict, type(None)))
            or not isinstance(payload.get("operationName"), (str, type(None)))
        ):
            return JsonResponse(
                {
                    "code": "VALIDATION_ERROR",
                    "message": "Expected query string, variables object and operationName string.",
                },
                status=400,
            )
        response = super().dispatch(request, *args, **kwargs)
        response["Cache-Control"] = "no-store"
        return response


def csrf_failure(request: HttpRequest, reason: str = "") -> JsonResponse:
    return JsonResponse({"code": "CSRF_FAILED", "message": "CSRF verification failed."}, status=403)


def not_found(request: HttpRequest, exception: Exception) -> JsonResponse:
    return JsonResponse({"code": "NOT_FOUND", "message": "Resource not found."}, status=404)


def server_error(request: HttpRequest) -> JsonResponse:
    return JsonResponse({"code": "INTERNAL_ERROR", "message": "Internal server error."}, status=500)
