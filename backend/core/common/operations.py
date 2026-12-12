from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from django.db import IntegrityError, transaction

from backend.core.common.models import OperationLock
from backend.core.errors import DomainError
from backend.core.projects.models import Project


@contextmanager
def operation(project: Project) -> Iterator[UUID]:
    """One persistent lock per long entrypoint, no open transaction across the yield.

    The operation UUID is also the new search/research run ID and ApiCall.operation_id.
    Crash locks remain for explicit reconciliation; no automatic stealing or timeout.
    """
    try:
        with transaction.atomic():
            lock = OperationLock.objects.create(key=f"project:{project.id}")
    except IntegrityError:
        raise DomainError(
            "OPERATION_IN_PROGRESS", "A project operation is already in progress."
        ) from None
    try:
        yield lock.operation_id
    finally:
        OperationLock.objects.filter(key=lock.key, operation_id=lock.operation_id).delete()
