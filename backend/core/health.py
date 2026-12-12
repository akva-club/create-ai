import strawberry
from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import ensure_csrf_cookie

from backend.core.api.http import method_error
from backend.core.database import database_connected


@ensure_csrf_cookie
def health(request: HttpRequest) -> JsonResponse:
    """Health."""
    if request.method != "GET":
        return method_error(["GET"])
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


@strawberry.type
class HealthQuery:
    @strawberry.field
    def health(self) -> str:
        """Health."""
        return "OK" if database_connected() else "ERROR"
