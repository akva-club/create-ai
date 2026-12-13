from allauth.socialaccount.adapter import get_adapter
from allauth.socialaccount.providers.google.views import oauth2_callback
from django.conf import settings
from django.contrib.auth import logout
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.csrf import ensure_csrf_cookie

from backend.core.api.http import http_error, method_error, private_json
from backend.core.sessions.guests import (
    TRANSFERRED_GUEST,
    guest_owner,
    open_workspace,
    transfer_workspace,
)


def session_response(request: HttpRequest) -> JsonResponse:
    """Expose a storage scope for guests and profile fields only for Google accounts."""
    guest_id = guest_owner(request)
    account = request.user.is_authenticated and guest_id is None
    transferred = request.session.get(TRANSFERRED_GUEST) if account else None
    return private_json(
        {
            "authenticated": account,
            "user": {
                "id": str(request.user.pk),
                "email": request.user.email,
                "displayName": request.user.get_full_name(),
            }
            if account
            else None,
            **({"guestId": str(guest_id)} if guest_id is not None else {}),
            **({"transferredGuestId": str(transferred)} if transferred else {}),
            "providers": settings.SOCIAL_AUTH.configured_providers(),
            "authOrigin": settings.SOCIAL_AUTH.backend_origin,
        }
    )


@ensure_csrf_cookie
def session(request: HttpRequest) -> JsonResponse:
    """Read or terminate the current guest or account session."""
    if request.method not in {"GET", "DELETE"}:
        return method_error(["GET", "DELETE"])
    if request.method == "DELETE":
        logout(request)
    return session_response(request)


def guest_session(request: HttpRequest) -> JsonResponse:
    """Start an isolated guest session without accepting an identity from the client."""
    if request.method != "POST":
        return method_error(["POST"])
    if request.GET or request.content_type == "multipart/form-data" or request.body:
        return http_error("VALIDATION_ERROR", "Guest sessions accept no input.", 400)
    open_workspace(request)
    return session_response(request)


def google_callback(request: HttpRequest) -> HttpResponse:
    """Capture the guest before allauth rotates the session on successful Google login."""
    guest_id = guest_owner(request)
    response = oauth2_callback(request)
    if (
        guest_id is not None
        and request.user.is_authenticated
        and request.user.pk != guest_id
        and transfer_workspace(guest_id, request.user)
    ):
        request.session[TRANSFERRED_GUEST] = guest_id
    return response


def google_login(request: HttpRequest) -> HttpResponse:
    """Start a CSRF-protected Google redirect using fixed callback and return destinations."""
    if request.method != "POST":
        return method_error(["POST"])
    configuration = settings.SOCIAL_AUTH
    if not configuration.configured_providers()["google"]:
        return http_error(
            "AUTH_NOT_CONFIGURED", "The authentication provider is not configured.", 503
        )
    if request.user.is_authenticated and guest_owner(request) is None:
        return http_error("ALREADY_AUTHENTICATED", "Sign out before starting another login.", 409)
    if (
        request.GET
        or set(request.POST) - {"csrfmiddlewaretoken"}
        or request.FILES
        or request.content_type
        not in {"", "application/x-www-form-urlencoded", "multipart/form-data"}
    ):
        return http_error("VALIDATION_ERROR", "Provider login accepts only a CSRF form token.", 400)
    if request.build_absolute_uri("/").rstrip("/") != configuration.backend_origin:
        return http_error(
            "AUTH_ORIGIN_MISMATCH", "Use the configured backend origin for login.", 400
        )
    identity_provider = get_adapter(request).get_provider(request, "google")
    response = identity_provider.redirect(
        request, "login", next_url=f"{configuration.frontend_origin}/auth/callback", headless=True
    )
    response["Cache-Control"] = "private,no-store"
    return response
