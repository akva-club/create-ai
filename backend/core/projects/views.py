import json

from django.http import HttpRequest, HttpResponse, JsonResponse
from pydantic import JsonValue

from backend.core.api.http import method_error
from backend.core.common.types import JsonObject
from backend.core.common.validation import identifier
from backend.core.errors import DomainError
from backend.core.projects.serialization import export_payload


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
    """Project export."""
    if request.method != "GET":
        return method_error(["GET"])
    if not request.user.is_authenticated:
        return JsonResponse(
            {"code": "AUTH_REQUIRED", "message": "Authentication is required."}, status=401
        )
    format_ = request.GET.get("format", "json")
    try:
        identifier(project_id)
        if format_ not in {"json", "md"}:
            raise DomainError("VALIDATION_ERROR", "The format must be json or md.")
    except DomainError as error:
        return JsonResponse({"code": error.code, "message": error.message}, status=400)
    try:
        payload = export_payload(request.user, project_id)
    except DomainError:
        return JsonResponse(
            {"code": "NOT_FOUND", "message": "The project is unavailable."}, status=404
        )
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
