from django.contrib.auth import authenticate, login, logout
from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import ensure_csrf_cookie

from backend.core.api.http import http_error, method_error, read_json
from backend.core.errors import DomainError


def session_state(request: HttpRequest) -> JsonResponse:
    """Return the current authentication state without creating a session."""
    response = JsonResponse(
        {
            "authenticated": request.user.is_authenticated,
            "username": request.user.get_username() if request.user.is_authenticated else None,
        }
    )
    response["Cache-Control"] = "private,no-store"
    return response


@ensure_csrf_cookie
def session(request: HttpRequest) -> JsonResponse:
    """Read, establish, or terminate a CSRF-protected session."""
    if request.method not in {"GET", "POST", "DELETE"}:
        return method_error(["GET", "POST", "DELETE"])
    if request.method == "POST":
        try:
            payload = read_json(request)
            password = payload.get("password")
            if (
                set(payload) != {"password"}
                or not isinstance(password, str)
                or len(password) > 1024
            ):
                raise DomainError(
                    "VALIDATION_ERROR", "Expected password string (up to 1024 characters)."
                )
        except DomainError as error:
            return http_error(error.code, error.message, 400)
        user = authenticate(request, username="demo", password=password)
        if user is None:
            return http_error("AUTH_REQUIRED", "Incorrect password.", 401)
        login(request, user)
    elif request.method == "DELETE":
        logout(request)
    return session_state(request)
