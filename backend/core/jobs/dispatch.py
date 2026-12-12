"""Outbox delivery and recovery use database leases, never an open network transaction."""

from datetime import timedelta
from uuid import UUID

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from backend.core.jobs.models import Job, Outbox
from backend.core.jobs.services import TERMINAL, end, event


def reserve_publication() -> UUID | None:
    """Lease one due publication; republish unclaimed jobs to recover broker message loss."""
    now = timezone.now()
    with transaction.atomic():
        outbox = (
            Outbox.objects.select_for_update(skip_locked=True)
            .filter(job__status=Job.Status.QUEUED)
            .filter(Q(claimed_until=None) | Q(claimed_until__lt=now))
            .filter(Q(published_at=None) | Q(published_at__lt=now - timedelta(seconds=10)))
            .order_by("job__created_at")
            .first()
        )
        if outbox is None:
            return None
        outbox.claimed_until = now + timedelta(seconds=5)
        outbox.save(update_fields=["claimed_until"])
        return outbox.job_id


def recover() -> None:
    """Expire old work and fence/requeue one safe browser read after an abandoned lease."""
    now = timezone.now()
    identifiers = list(
        Job.objects.exclude(status__in=TERMINAL)
        .filter(Q(deadline__lte=now) | Q(lease_until__lt=now))
        .values_list("id", flat=True)[:100]
    )
    for identifier in identifiers:
        with transaction.atomic():
            job = Job.objects.select_for_update().get(pk=identifier)
            if job.status in TERMINAL:
                continue
            if job.deadline <= now:
                end(job, Job.Status.EXPIRED)
            elif job.lease_until and job.lease_until < now:
                job.epoch += 1
                job.lease_until = None
                job.status = Job.Status.QUEUED
                job.save(update_fields=["epoch", "lease_until", "status"])
                if job.epoch >= 4:
                    end(
                        job,
                        Job.Status.FAILED,
                        "WORKER_LOST",
                        "Browser ownership could not be recovered.",
                    )
                else:
                    event(job, "status", {"status": job.status, "reason": "WORKER_LOST"})
                    Outbox.objects.filter(job=job).update(published_at=None, claimed_until=None)
