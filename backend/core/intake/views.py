"""CSRF-protected task analysis for guests and stored conversations for accounts."""

from datetime import date
from uuid import UUID

from django.http import HttpRequest, HttpResponse, JsonResponse
from django.utils import timezone
from pydantic import BaseModel, ValidationError

from backend.core.api.http import http_error, method_error, read_json
from backend.core.application import conversation_service, intake_service
from backend.core.common.types import JsonObject
from backend.core.errors import DomainError
from backend.core.intake.contracts import (
    ConversationHistory,
    FactsUpdate,
    IntakeRequest,
    TurnRequest,
)
from backend.core.intake.drafts import DraftRequest
from backend.core.intake.serialization import conversation_payload, conversation_summary
from backend.core.sessions.decorators import authenticated_http

STATUS = {
    "AUTH_REQUIRED": 401,
    "STALE_BRIEF": 409,
    "SOURCE_CHANGED": 400,
    "SPEND_CONFIRMATION_REQUIRED": 400,
    "NOT_FOUND": 404,
    "VALIDATION_ERROR": 400,
    "UNSUPPORTED_SOURCE": 400,
    "CONVERSATION_LIMIT": 409,
    "CONVERSATION_CHANGED": 409,
}


def private(payload: JsonObject, status: int = 200) -> JsonResponse:
    """Return a JSON response that no shared cache may keep."""
    response = JsonResponse(payload, status=status)
    response["Cache-Control"] = "private,no-store"
    return response


def failure(error: DomainError) -> JsonResponse:
    """Map a domain error to its HTTP status; provider and model failures are 503."""
    return http_error(error.code, error.message, STATUS.get(error.code, 503))


def user_today(request: HttpRequest) -> date:
    """Return the user's calendar date from ``X-Client-Date``, or the server date without it.

    Time zones put a calendar date at most one day from the server's, so a malformed date
    or one further away raises VALIDATION_ERROR.
    """
    server = timezone.localdate()
    value = request.headers.get("X-Client-Date")
    if value is None:
        return server
    try:
        client = date.fromisoformat(value)
    except ValueError:
        raise DomainError("VALIDATION_ERROR", "X-Client-Date must use YYYY-MM-DD.") from None
    if len(value) != 10 or abs((client - server).days) > 1:
        raise DomainError("VALIDATION_ERROR", "X-Client-Date must be today's local date.")
    return client


def parsed[T: BaseModel](request: HttpRequest, contract: type[T], message: str) -> T:
    """Validate a JSON body against a contract; raise VALIDATION_ERROR with ``message``."""
    try:
        return contract.model_validate(read_json(request))
    except ValidationError:
        raise DomainError("VALIDATION_ERROR", message) from None


def analyze(request: HttpRequest) -> JsonResponse:
    """Return a guest proposal or create a release for the signed-in account."""
    if request.method != "POST":
        return method_error(["POST"])
    try:
        payload = parsed(
            request,
            IntakeRequest,
            "Use alternating messages ending with user; limit 15 messages and 8000 characters.",
        )
        result = intake_service().analyze(payload, request.user, today=user_today(request))
    except DomainError as error:
        return failure(error)
    return private(result.model_dump(mode="json", by_alias=True))


def draft(request: HttpRequest) -> JsonResponse:
    """Start a campaign brief or run its next step; each call makes at most one model request."""
    if request.method != "POST":
        return method_error(["POST"])
    try:
        payload = parsed(
            request,
            DraftRequest,
            "Send the link messages or an upload ID to start, or the draft token to continue.",
        )
        result = intake_service().draft(payload, request.user, today=user_today(request))
    except DomainError as error:
        return failure(error)
    # Only the unused top-level member is left out; nested nulls mean unknown values.
    payload = result.model_dump(mode="json", by_alias=True)
    return private({key: value for key, value in payload.items() if value is not None})


@authenticated_http
def conversations(request: HttpRequest) -> HttpResponse:
    """List the account's conversations or start one from complete earlier turns."""
    if request.method not in {"GET", "POST"}:
        return method_error(["GET", "POST"])
    service = conversation_service()
    try:
        if request.method == "GET":
            return private(
                {
                    "conversations": [
                        conversation_summary(item, item.message_count)
                        for item in service.conversations(request.user)
                    ]
                }
            )
        history = parsed(
            request,
            ConversationHistory,
            "Use complete alternating turns starting with user; limit 40 messages.",
        )
        return private(conversation_payload(service.start(request.user, history)), 201)
    except DomainError as error:
        return failure(error)


@authenticated_http
def conversation(request: HttpRequest, conversation_id: UUID) -> HttpResponse:
    """Read or delete one conversation of the account."""
    if request.method not in {"GET", "DELETE"}:
        return method_error(["GET", "DELETE"])
    service = conversation_service()
    try:
        if request.method == "GET":
            return private(conversation_payload(service.owned(request.user, conversation_id)))
        service.delete(request.user, conversation_id)
        return HttpResponse(status=204)
    except DomainError as error:
        return failure(error)


@authenticated_http
def messages(request: HttpRequest, conversation_id: UUID) -> HttpResponse:
    """Answer the next user message of a conversation and return the stored conversation."""
    if request.method != "POST":
        return method_error(["POST"])
    try:
        turn = parsed(request, TurnRequest, "Send one message of 1-2000 characters.")
        result = conversation_service().send(
            request.user, conversation_id, turn, today=user_today(request)
        )
        return private(conversation_payload(result))
    except DomainError as error:
        return failure(error)


@authenticated_http
def facts(request: HttpRequest, conversation_id: UUID) -> HttpResponse:
    """Replace the facts the user keeps for a conversation."""
    if request.method != "PUT":
        return method_error(["PUT"])
    try:
        update = parsed(
            request, FactsUpdate, "List each known fact once with a value of 1-120 characters."
        )
        result = conversation_service().update_facts(request.user, conversation_id, update)
        return private(conversation_payload(result))
    except DomainError as error:
        return failure(error)
