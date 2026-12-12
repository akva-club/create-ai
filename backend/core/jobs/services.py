"""Transactional browser job admission, ownership, controls, and terminal state."""

import hashlib
import json
from datetime import datetime, timedelta
from uuid import UUID

from django.conf import settings
from django.contrib.auth.models import User
from django.db import connection, transaction
from django.utils import timezone

from backend.core.browser.contracts import BrowserControl, BrowserRequest, navigation_url
from backend.core.common.types import Actor, JsonObject
from backend.core.errors import DomainError
from backend.core.jobs.models import Job, JobCommand, JobEvent, Outbox

TERMINAL = {Job.Status.SUCCEEDED, Job.Status.FAILED, Job.Status.CANCELLED, Job.Status.EXPIRED}


def holds_execution_lease(job: Job, epoch: int, now: datetime) -> bool:
    """Authorize worker writes only inside the current epoch, lease, and total deadline."""
    return (
        job.epoch == epoch
        and job.status not in TERMINAL
        and job.lease_until is not None
        and now < job.lease_until
        and now < job.deadline
    )


def event(job: Job, kind: str, data: JsonObject) -> None:
    """Append an ordered event while the caller holds this job's transaction row lock."""
    job.event_sequence += 1
    job.save(update_fields=["event_sequence"])
    JobEvent.objects.create(job=job, sequence=job.event_sequence, kind=kind, data=data)


def owned(actor: Actor, job_id: UUID, *, lock: bool = False) -> Job:
    """Read an owned job without exposing whether another account's identifier exists."""
    if actor is None or not actor.is_authenticated:
        raise DomainError("AUTH_REQUIRED", "Sign in with Google to research sources.")
    query = Job.objects.select_for_update() if lock else Job.objects
    job = query.filter(pk=job_id, owner=actor).first()
    if job is None:
        raise DomainError("NOT_FOUND", "Browser operation not found.")
    return job


def submit(
    actor: Actor,
    request: BrowserRequest,
    *,
    scope: str = "",
    automatic: bool = False,
    reference: str | None = None,
    subject: str = "",
) -> Job:
    """Reserve capacity and create a replay-safe job and outbox atomically without network I/O."""
    if actor is None or not actor.is_authenticated:
        raise DomainError("AUTH_REQUIRED", "Sign in with Google to research sources.")
    payload: JsonObject = {"target": request.target}
    if scope:
        payload.update(scope=scope, automatic=automatic)
        if subject:
            payload["subject"] = subject
    if reference is not None:
        if (
            not scope
            or not automatic
            or not reference.startswith("https://")
            or len(reference) > 2000
        ):
            raise DomainError("VALIDATION_ERROR", "Invalid automatic research reference.")
        payload["reference"] = navigation_url(reference)
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [47192114])
        User.objects.select_for_update().get(pk=actor.pk)
        existing = Job.objects.filter(owner=actor, idempotency_key=request.key).first()
        if existing:
            if existing.payload_hash != digest:
                raise DomainError(
                    "IDEMPOTENCY_CONFLICT", "This key belongs to a different request."
                )
            return existing
        active = Job.objects.exclude(status__in=TERMINAL)
        if (
            active.filter(owner=actor).count() >= 2
            or active.count() >= settings.BROWSER_MAX_PENDING
        ):
            raise DomainError("CAPACITY_LIMIT", "Browser capacity is full. Try again later.")
        job = Job.objects.create(
            owner=actor,
            idempotency_key=request.key,
            payload_hash=digest,
            input=payload,
            deadline=timezone.now() + timedelta(seconds=settings.BROWSER_SESSION_SECONDS),
        )
        Outbox.objects.create(job=job)
        event(job, "status", {"status": job.status})
        return job


def control(actor: Actor, job_id: UUID, command: BrowserControl) -> Job:
    """Persist a command, rejecting stale ownership and conflicting idempotent guidance."""
    with transaction.atomic():
        job = owned(actor, job_id, lock=True)
        if command.epoch != job.epoch:
            raise DomainError("STALE_SESSION", "Refresh the browser session before controlling it.")
        if job.status in TERMINAL:
            return job
        previous = JobCommand.objects.filter(job=job, key=command.key).first()
        if previous:
            if previous.target != command.target or previous.action != command.action:
                raise DomainError("IDEMPOTENCY_CONFLICT", "Command key has a different payload.")
            return job
        if job.commands.count() >= 50:
            raise DomainError("ACTION_LIMIT", "The session command limit was reached.")
        if command.action == "guide":
            if job.input.get("automatic"):
                raise DomainError("VALIDATION_ERROR", "Only manual research accepts guidance.")
            if job.commands.filter(action="guide").count() >= 7:
                raise DomainError("ACTION_LIMIT", "A session accepts at most seven guidance steps.")
            JobCommand.objects.create(
                job=job, key=command.key, target=command.target, action=command.action
            )
            event(job, "guidance_received", {"key": str(command.key), "target": command.target})
        else:
            if job.control in {"cancel", "finish"}:
                return job
            JobCommand.objects.create(job=job, key=command.key, target="", action=command.action)
            job.control = command.action
            job.save(update_fields=["control"])
            if job.status == Job.Status.QUEUED and command.action in {"cancel", "finish"}:
                end(job, Job.Status.CANCELLED)
            else:
                event(job, "control_received", {"action": command.action})
        return job


def claim(job_id: UUID) -> int | None:
    """Acquire a new fenced browser epoch only for an unclaimed, unexpired queued job."""
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [47192115])
        job = Job.objects.select_for_update().get(pk=job_id)
        if job.status != Job.Status.QUEUED:
            return None
        if job.deadline <= timezone.now():
            end(job, Job.Status.EXPIRED)
            return None
        running = Job.objects.filter(
            status__in=[Job.Status.RUNNING, Job.Status.PAUSED, Job.Status.WAITING]
        )
        if (
            running.filter(owner_id=job.owner_id).exists()
            or running.count() >= settings.BROWSER_MAX_RUNNING
        ):
            return None
        job.epoch += 1
        job.status = Job.Status.RUNNING
        job.lease_until = timezone.now() + timedelta(seconds=30)
        job.save(update_fields=["epoch", "status", "lease_until"])
        event(job, "status", {"status": job.status, "epoch": job.epoch})
        return job.epoch


def end(job: Job, status: str, code: str = "", message: str = "") -> None:
    """Commit a terminal state and its event under the existing job row lock."""
    job.status, job.error_code, job.error = status, code, message
    job.finished_at = timezone.now()
    job.lease_until = None
    job.save(update_fields=["status", "error_code", "error", "finished_at", "lease_until"])
    event(job, "status", {"status": status, "code": code, "message": message})


def finish(job_id: UUID, epoch: int, status: str, code: str = "", message: str = "") -> None:
    """Finalize a live owner or expire its deadline; leave abandoned leases for recovery."""
    with transaction.atomic():
        job = Job.objects.select_for_update().get(pk=job_id)
        if job.epoch == epoch and job.status not in TERMINAL:
            now = timezone.now()
            if job.deadline <= now:
                end(job, Job.Status.EXPIRED)
            elif holds_execution_lease(job, epoch, now):
                end(job, status, code, message)
