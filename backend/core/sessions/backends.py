"""Restore guest and Google sessions without accepting local credentials."""

from django.contrib.auth.backends import BaseBackend
from django.contrib.auth.models import User
from django.http import HttpRequest


class SocialSessionBackend(BaseBackend):
    """Allow server-issued sessions and reject credential authentication."""

    def authenticate(self, request: HttpRequest | None, **credentials: object) -> None:
        """Reject every direct credential attempt, including existing account passwords."""
        return None

    def get_user(self, user_id: int) -> User | None:
        """Restore an active account from an authenticated Django session."""
        return User.objects.filter(pk=user_id, is_active=True).first()
