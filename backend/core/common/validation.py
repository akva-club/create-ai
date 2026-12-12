from typing import NoReturn
from uuid import UUID

from backend.core.errors import DomainError

MAX_MONEY = 100_000_000


def invalid(message: str = "Invalid input.") -> NoReturn:
    """Invalid."""
    raise DomainError("VALIDATION_ERROR", message)


def identifier(value: object) -> UUID:
    """Identifier."""
    try:
        return UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        invalid()


def integer(value: object, maximum: int = MAX_MONEY) -> int:
    """Integer."""
    if type(value) is not int or not 0 <= value <= maximum:
        invalid("The number is outside the permitted range.")
    return value


def clean_list(values: object, maximum: int) -> list[str]:
    """Clean list."""
    if not isinstance(values, list) or any(not isinstance(v, str) for v in values):
        invalid()
    result = list(dict.fromkeys(v.strip() for v in values if v.strip()))
    if len(result) > maximum:
        invalid()
    return result
