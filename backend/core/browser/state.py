"""Fenced worker persistence, independent of browser and network I/O."""

from datetime import timedelta
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from backend.core.browser.models import PageCapture
from backend.core.common.types import JsonObject
from backend.core.jobs.models import Job, JobCommand
from backend.core.jobs.services import event, holds_execution_lease


class SessionState:
    """Own short database transactions for one browser execution epoch."""

    def __init__(self, job_id: UUID, epoch: int) -> None:
        """Bind immutable ownership; never keep an ORM transaction across browser actions."""
        self.job_id, self.epoch = job_id, epoch

    def observe(self) -> Job | None:
        """Renew a live lease or return no ownership after a deadline, logout, or takeover."""
        with transaction.atomic():
            job = Job.objects.select_for_update().get(pk=self.job_id)
            if not holds_execution_lease(job, self.epoch, timezone.now()):
                return None
            job.lease_until = timezone.now() + timedelta(seconds=30)
            job.save(update_fields=["lease_until"])
            return job

    def status(self, value: str) -> None:
        """Publish an applied state transition only while this epoch still owns execution."""
        with transaction.atomic():
            job = Job.objects.select_for_update().get(pk=self.job_id)
            if holds_execution_lease(job, self.epoch, timezone.now()) and job.status != value:
                job.status = value
                job.save(update_fields=["status"])
                event(job, "status", {"status": value})

    def emit(self, kind: str, data: JsonObject) -> None:
        """Append a real action event with a fenced, transactionally ordered sequence."""
        with transaction.atomic():
            job = Job.objects.select_for_update().get(pk=self.job_id)
            if holds_execution_lease(job, self.epoch, timezone.now()):
                event(job, kind, data)

    def next_guidance(self) -> tuple[UUID, str] | None:
        """Read the earliest unapplied guidance; receipt is separate from application."""
        command = (
            JobCommand.objects.filter(job_id=self.job_id, action="guide", completed_at=None)
            .order_by("created_at")
            .first()
        )
        return (command.key, command.target) if command else None

    def applied(self, key: UUID) -> None:
        """Mark guidance applied at a safe action boundary, retaining its original identity."""
        with transaction.atomic():
            job = Job.objects.select_for_update().get(pk=self.job_id)
            if not holds_execution_lease(job, self.epoch, timezone.now()):
                return
            changed = JobCommand.objects.filter(job=job, key=key, applied_at=None).update(
                applied_at=timezone.now()
            )
            if changed:
                event(job, "guidance_applied", {"key": str(key)})

    def completed(self, key: UUID) -> None:
        """Checkpoint completed guidance so recovered execution resumes unfinished work."""
        with transaction.atomic():
            job = Job.objects.select_for_update().get(pk=self.job_id)
            if holds_execution_lease(job, self.epoch, timezone.now()):
                JobCommand.objects.filter(job=job, key=key).update(completed_at=timezone.now())

    def begin_navigation(self, url: str) -> None:
        """Reserve navigation against the durable budget, including recovered attempts."""
        from backend.core.errors import DomainError

        with transaction.atomic():
            job = Job.objects.select_for_update().get(pk=self.job_id)
            if not holds_execution_lease(job, self.epoch, timezone.now()):
                raise DomainError("OWNERSHIP_LOST", "This worker no longer owns the browser.")
            if job.navigation_count >= 8:
                raise DomainError("ACTION_LIMIT", "The session navigation limit was reached.")
            job.navigation_count += 1
            job.save(update_fields=["navigation_count"])
            event(job, "navigation", {"url": url})

    def capture(
        self,
        url: str,
        title: str,
        text: str,
        digest: str,
        path: str,
        size: int,
        *,
        parser_version: str = "page-text-v1",
    ) -> None:
        """Register verified immutable bytes only if this execution epoch remains current."""
        with transaction.atomic():
            job = Job.objects.select_for_update().get(pk=self.job_id)
            if not holds_execution_lease(job, self.epoch, timezone.now()):
                return
            capture, created = PageCapture.objects.get_or_create(
                job=job,
                url=url[:2000],
                content_hash=digest,
                defaults={
                    "title": title[:500],
                    "text": text[:20000],
                    "artifact_path": path,
                    "byte_size": size,
                    "parser_version": parser_version,
                },
            )
            if created:
                event(
                    job,
                    "capture",
                    {"id": str(capture.id), "url": capture.url, "title": capture.title},
                )
