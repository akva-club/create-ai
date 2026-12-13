import json

from django.http import HttpRequest, HttpResponse
from pydantic import JsonValue

from backend.core.api.http import http_error, method_error
from backend.core.common.types import JsonObject
from backend.core.errors import DomainError
from backend.core.projects.serialization import export_payload
from backend.core.projects.services import ProjectUnavailable


def markdown_export(payload: JsonObject) -> str:
    """Build the downloadable Markdown representation of a redacted project export."""

    def block(value: JsonValue) -> str:
        """Encode exported JSON safely inside a Markdown code fence."""
        content = json.dumps(value, ensure_ascii=False, indent=2)
        # A saved caption/draft cannot close the fenced block in the downloaded Markdown.
        return "```json\n" + content.replace("`", "\\u0060") + "\n```\n"

    metadata = {k: v for k, v in payload["project"].items() if k not in payload["history"]}
    parts = ["# AKVA CLUB project\n", block(metadata)]
    for key, records in payload["history"].items():
        parts.extend([f"## {key}\n", block(records)])
    parts.extend(["## sources\n", block(payload["sources"])])
    return "\n".join(parts)


def project_export(request: HttpRequest, project_id: str) -> HttpResponse:
    """Download a private export without revealing whether a foreign project exists."""
    if request.method != "GET":
        return method_error(["GET"])
    if not request.user.is_authenticated:
        return http_error("AUTH_REQUIRED", "Authentication is required.", 401)
    format_ = request.GET.get("format", "json")
    if format_ not in {"json", "md"}:
        return http_error("VALIDATION_ERROR", "The format must be json or md.", 400)
    try:
        payload = export_payload(request.user, project_id)
    except ProjectUnavailable as error:
        return http_error("NOT_FOUND", error.message, 404)
    except DomainError as error:
        if error.code != "VALIDATION_ERROR":
            raise
        return http_error(error.code, error.message, 400)
    if format_ == "json":
        body = json.dumps(payload, ensure_ascii=False, indent=2)
        content_type = "application/json; charset=utf-8"
    else:
        body = markdown_export(payload)
        content_type = "text/markdown; charset=utf-8"
    response = HttpResponse(body, content_type=content_type)
    response["Content-Disposition"] = (
        f'attachment; filename="akva-{payload["project"]["id"]}.{format_}"'
    )
    response["Cache-Control"] = "private,no-store"
    return response
