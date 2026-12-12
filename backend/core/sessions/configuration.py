"""Validated deployment configuration for Google authentication."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured
from pydantic import JsonValue


def origin(value: str) -> str:
    """Require an HTTPS origin, allowing HTTP only for local development hosts."""
    parsed = urlsplit(value)
    try:
        port = parsed.port
    except ValueError as error:
        raise ImproperlyConfigured("Invalid authentication origin port.") from error
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
        or port == 0
        or (parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"})
    ):
        raise ImproperlyConfigured("Authentication origins must be HTTPS or local HTTP origins.")
    return value.rstrip("/")


@dataclass(frozen=True)
class SocialAuthConfiguration:
    """Own provider credentials and canonical origins without exposing secrets in API output."""

    backend_origin: str
    frontend_origin: str
    google_client_id: str
    google_client_secret: str
    cookie_domain: str | None = None

    @classmethod
    def from_environment(cls, environment: Mapping[str, str]) -> SocialAuthConfiguration:
        """Normalize explicit environment configuration without network or database access."""
        configuration = cls(
            backend_origin=origin(environment.get("AUTH_BACKEND_ORIGIN", "http://127.0.0.1:8000")),
            frontend_origin=origin(
                environment.get("AUTH_FRONTEND_ORIGIN", "http://127.0.0.1:5173")
            ),
            google_client_id=environment.get("GOOGLE_CLIENT_ID", "").strip(),
            google_client_secret=environment.get("GOOGLE_CLIENT_SECRET", "").strip(),
            cookie_domain=environment.get("AUTH_COOKIE_DOMAIN", "").strip().lower() or None,
        )
        backend = urlsplit(configuration.backend_origin)
        frontend = urlsplit(configuration.frontend_origin)
        if configuration.cookie_domain is not None:
            label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
            if (
                len(configuration.cookie_domain) > 253
                or not re.fullmatch(rf"{label}(?:\.{label})+", configuration.cookie_domain)
                or backend.scheme != "https"
                or frontend.scheme != "https"
                or any(
                    host != configuration.cookie_domain
                    and not host.endswith("." + configuration.cookie_domain)
                    for host in (backend.hostname, frontend.hostname)
                    if host is not None
                )
            ):
                raise ImproperlyConfigured(
                    "AUTH_COOKIE_DOMAIN must contain both HTTPS authentication hosts."
                )
        elif (backend.scheme, backend.hostname) != (frontend.scheme, frontend.hostname):
            raise ImproperlyConfigured(
                "Different authentication hosts require an explicit AUTH_COOKIE_DOMAIN."
            )
        return configuration

    def configured_providers(self) -> dict[str, bool]:
        """Report Google readiness only when both server credentials are configured."""
        return {"google": bool(self.google_client_id and self.google_client_secret)}

    def provider_settings(self) -> dict[str, dict[str, JsonValue]]:
        """Build the library's provider settings from the single deployment configuration."""
        return {
            "google": {
                "APPS": [{"client_id": self.google_client_id, "secret": self.google_client_secret}],
                "SCOPE": ["openid", "profile", "email"],
                "OAUTH_PKCE_ENABLED": True,
            },
        }
