"""Place before CsrfViewMiddleware; Django authentication middleware must also be enabled."""

from collections.abc import Callable

from django.core.exceptions import RequestDataTooBig, TooManyFilesSent
from django.http import HttpRequest, HttpResponse
from django.http.multipartparser import MultiPartParserError
from django.utils.deprecation import MiddlewareMixin

from backend.core.api.http import http_error
from backend.core.uploads.services import AudioSizeLimitHandler


class UploadRequestMiddleware(MiddlewareMixin):
    def process_view(
        self,
        request: HttpRequest,
        view_func: Callable[..., HttpResponse],
        view_args: tuple[object, ...],
        view_kwargs: dict[str, object],
    ) -> HttpResponse | None:
        """Authorize marked views and enforce multipart limits before CSRF body parsing."""
        if getattr(view_func, "session_required", False) and not request.user.is_authenticated:
            return http_error("AUTH_REQUIRED", "Authentication is required.", 401)
        if (
            getattr(view_func, "audio_upload", False)
            and request.method == "POST"
            and request.content_type == "multipart/form-data"
        ):
            request.upload_handlers.insert(0, AudioSizeLimitHandler(request))
            try:
                # Parse here so transport validation errors also have the HTTP JSON contract.
                _ = request.FILES
            except (MultiPartParserError, RequestDataTooBig, TooManyFilesSent):
                return http_error("VALIDATION_ERROR", "Invalid multipart upload.", 400)
            error = getattr(request, "audio_upload_error", None)
            if error:
                return http_error("VALIDATION_ERROR", error, 400)
        return None
