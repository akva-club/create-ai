"""Authenticated HTTP boundaries with an early body-parsing marker."""

from collections.abc import Callable
from functools import wraps
from typing import Concatenate

from django.http import HttpRequest, HttpResponse

from backend.core.api.http import http_error


def authenticated_http[**P](
    view: Callable[Concatenate[HttpRequest, P], HttpResponse],
) -> Callable[Concatenate[HttpRequest, P], HttpResponse]:
    """Reject unauthenticated requests and mark views for early upload authorization."""

    @wraps(view)
    def wrapped(request: HttpRequest, *args: P.args, **kwargs: P.kwargs) -> HttpResponse:
        """Authorize the actor before executing the HTTP view."""
        if not request.user.is_authenticated:
            return http_error("AUTH_REQUIRED", "Authentication is required.", 401)
        return view(request, *args, **kwargs)

    wrapped.session_required = True
    return wrapped
