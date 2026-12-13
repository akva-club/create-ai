"""Private workspaces for visitors who have not connected a Google account."""

from uuid import uuid4

from django.contrib.auth import login
from django.contrib.auth.models import User
from django.db import transaction
from django.http import HttpRequest

from backend.core.intake.models import Conversation
from backend.core.jobs.models import Job
from backend.core.projects.models import Project
from backend.core.uploads.models import Upload

GUEST_OWNER = "guest_owner"
TRANSFERRED_GUEST = "transferred_guest"


def guest_owner(request: HttpRequest) -> int | None:
    """Trust only the guest marker bound to the current server-side session owner."""
    if request.user.is_authenticated and request.session.get(GUEST_OWNER) == request.user.pk:
        return request.user.pk
    return None


@transaction.atomic
def open_workspace(request: HttpRequest) -> None:
    """Reuse the current workspace or give this browser a passwordless project owner."""
    if request.user.is_authenticated:
        return
    owner = User.objects.create_user(username=f"guest-{uuid4().hex}")
    login(request, owner)
    request.session[GUEST_OWNER] = owner.pk


@transaction.atomic
def transfer_workspace(guest_id: int, account: User) -> bool:
    """Move a verified session's work once, retaining project IDs and running jobs."""
    guest = User.objects.select_for_update().get(pk=guest_id)
    if not guest.is_active or guest.pk == account.pk:
        return False
    User.objects.select_for_update().get(pk=account.pk)
    jobs = Job.objects.filter(owner=guest)
    # Idempotency keys are unique within each owner, including after a merge.
    keys = Job.objects.filter(owner=account).values("idempotency_key")
    for job in jobs.filter(idempotency_key__in=keys):
        job.idempotency_key = uuid4()
        job.save(update_fields=["idempotency_key"])
    jobs.update(owner=account)
    Upload.objects.filter(owner=guest).update(owner=account)
    Project.objects.filter(owner=guest).update(owner=account)
    Conversation.objects.filter(owner=guest).update(owner=account)
    guest.is_active = False
    guest.save(update_fields=["is_active"])
    return True
