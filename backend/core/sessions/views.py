from allauth.socialaccount.adapter import get_adapter
from django.conf import settings
from django.contrib.auth import logout
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.csrf import ensure_csrf_cookie

from backend.core.api.http import http_error, method_error


def session_state(request: HttpRequest) -> JsonResponse:
    """Return the current authentication state without creating a session."""
    response = JsonResponse(
        {
            "authenticated": request.user.is_authenticated,
            "user": {
                "id": str(request.user.pk),
                "email": request.user.email,
                "displayName": request.user.get_full_name(),
            }
            if request.user.is_authenticated
            else None,
            "providers": settings.SOCIAL_AUTH.configured_providers(),
            "authOrigin": settings.SOCIAL_AUTH.backend_origin,
        }
    )
    response["Cache-Control"] = "private,no-store"
    return response


@ensure_csrf_cookie
def session(request: HttpRequest) -> JsonResponse:
    """Read or terminate a session; only provider callbacks can establish authentication."""
    if request.method not in {"GET", "DELETE"}:
        return method_error(["GET", "DELETE"])
    if request.method == "DELETE":
        logout(request)
    return session_state(request)


def provider_login(request: HttpRequest, provider: str) -> HttpResponse:
    """Start a CSRF-protected OAuth redirect using fixed provider and return destinations."""
    if request.method != "POST":
        return method_error(["POST"])
    configuration = settings.SOCIAL_AUTH
    providers = configuration.configured_providers()
    if provider not in providers:
        return http_error("NOT_FOUND", "Unknown authentication provider.", 404)
    if not providers[provider]:
        return http_error(
            "AUTH_NOT_CONFIGURED", "The authentication provider is not configured.", 503
        )
    if request.user.is_authenticated:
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
    identity_provider = get_adapter(request).get_provider(request, provider)
    response = identity_provider.redirect(
        request, "login", next_url=f"{configuration.frontend_origin}/auth/callback", headless=True
    )
    response["Cache-Control"] = "private,no-store"
    return response
