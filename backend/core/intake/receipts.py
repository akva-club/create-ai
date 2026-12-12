"""Signed release context for chat without repeated source or provider requests."""

from django.core import signing
from pydantic import ValidationError

from backend.core.errors import DomainError
from backend.core.intake.contracts import ReleaseContext

SOURCE_SALT = "intake.release-context"


def source_receipt(context: ReleaseContext) -> str:
    """Sign the dated facts and proposal without granting any project access."""
    token = signing.dumps(context.model_dump(mode="json"), salt=SOURCE_SALT, compress=True)
    if len(token) > 32768:
        raise DomainError("SCHEMA_CHANGED", "The release context exceeds the supported size.")
    return token


def observed_release(receipt: str) -> ReleaseContext:
    """Restore a historical observation without treating it as fresh or fetching the source."""
    try:
        return ReleaseContext.model_validate(signing.loads(receipt, salt=SOURCE_SALT))
    except (signing.BadSignature, ValidationError) as error:
        raise DomainError("VALIDATION_ERROR", "The release context is invalid.") from error
