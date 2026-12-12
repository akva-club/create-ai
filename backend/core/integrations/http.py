"""HTTP policies shared by external source clients."""

from urllib.request import HTTPRedirectHandler


class RefuseRedirects(HTTPRedirectHandler):
    """Reject redirects rather than following an unvalidated host or forwarding credentials."""

    def redirect_request(self, *args: object, **kwargs: object) -> None:
        """Surface each redirect as an HTTP error."""
        return None
