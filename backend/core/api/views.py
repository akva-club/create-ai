import json

from django.core.exceptions import RequestDataTooBig
from django.http import HttpRequest, HttpResponse, JsonResponse
from strawberry.django.views import GraphQLView
from strawberry.http import GraphQLHTTPResponse
from strawberry.types import ExecutionResult

from backend.core.api.http import method_error


class ApiGraphQLView(GraphQLView):
    """Domain resolvers enforce ownership; preserve Django's CSRF enforcement."""

    http_method_names = ["post"]

    def dispatch(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        """Validate the GraphQL transport envelope and preserve CSRF enforcement."""
        if request.method != "POST":
            return method_error(["POST"])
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

    def process_result(self, request: HttpRequest, result: ExecutionResult) -> GraphQLHTTPResponse:
        """Sanitize unexpected resolver failures while retaining public domain error codes."""
        response = super().process_result(request, result)
        if result.errors:
            for error, formatted in zip(result.errors, response.get("errors", []), strict=True):
                if error.original_error is not None and not error.extensions.get("code"):
                    formatted["message"] = "Internal server error."
                    formatted["extensions"] = {"code": "INTERNAL_ERROR"}
        return response
