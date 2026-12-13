from django.core.exceptions import RequestDataTooBig
from django.http import HttpRequest, HttpResponse
from strawberry.django.views import GraphQLView
from strawberry.http import GraphQLHTTPResponse
from strawberry.types import ExecutionResult

from backend.core.api.http import http_error, method_error
from backend.core.common.types import JsonObject


class InvalidGraphQLRequest(ValueError):
    """Carry a safe validation message from the GraphQL decoder to the HTTP boundary."""


class ApiGraphQLView(GraphQLView):
    """Domain resolvers enforce ownership; preserve Django's CSRF enforcement."""

    http_method_names = ["post"]

    def dispatch(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        """Validate the GraphQL transport envelope and preserve CSRF enforcement."""
        if request.method != "POST":
            return method_error(["POST"])
        if request.content_type != "application/json":
            return http_error("VALIDATION_ERROR", "Use Content-Type application/json.", 400)
        try:
            response = super().dispatch(request, *args, **kwargs)
        except (UnicodeDecodeError, RequestDataTooBig):
            return http_error("VALIDATION_ERROR", "Invalid JSON request body.", 400)
        except InvalidGraphQLRequest as error:
            return http_error("VALIDATION_ERROR", str(error), 400)
        response["Cache-Control"] = "no-store"
        return response

    def decode_json(self, data: str | bytes) -> JsonObject:
        """Validate Strawberry's decoded envelope before any resolver runs."""
        try:
            payload = super().decode_json(data)
        except ValueError as error:
            raise InvalidGraphQLRequest("Invalid JSON request body.") from error
        if (
            not isinstance(payload, dict)
            or not isinstance(payload.get("query"), str)
            or not isinstance(payload.get("variables"), (dict, type(None)))
            or not isinstance(payload.get("operationName"), (str, type(None)))
        ):
            raise InvalidGraphQLRequest(
                "Expected query string, variables object and operationName string."
            )
        return payload

    def process_result(self, request: HttpRequest, result: ExecutionResult) -> GraphQLHTTPResponse:
        """Sanitize unexpected resolver failures while retaining public domain error codes."""
        response = super().process_result(request, result)
        if result.errors:
            for error, formatted in zip(result.errors, response.get("errors", []), strict=True):
                if error.original_error is not None and not error.extensions.get("code"):
                    formatted["message"] = "Internal server error."
                    formatted["extensions"] = {"code": "INTERNAL_ERROR"}
        return response
