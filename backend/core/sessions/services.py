"""Session authorization checks shared by authenticated domain services."""

from backend.core.common.types import Actor
from backend.core.errors import DomainError


def authenticated(user: Actor) -> None:
    """Require an authenticated actor before domain access; raise AUTH_REQUIRED otherwise."""
    if user is None or not user.is_authenticated:
        raise DomainError("AUTH_REQUIRED", "Authentication is required.")
