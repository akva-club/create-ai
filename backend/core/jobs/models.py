"""PostgreSQL state for bounded, replay-safe background operations."""

from django.conf import settings
from django.db import models

from backend.core.common.models import Record


class Job(Record):
    class Status(models.TextChoices):
        QUEUED = "QUEUED"
        RUNNING = "RUNNING"
        PAUSED = "PAUSED"
        WAITING = "WAITING_FOR_USER"
        SUCCEEDED = "SUCCEEDED"
        FAILED = "FAILED"
        CANCELLED = "CANCELLED"
        EXPIRED = "EXPIRED"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    idempotency_key = models.UUIDField()
    payload_hash = models.CharField(max_length=64)
    input = models.JSONField()
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.QUEUED)
    epoch = models.PositiveIntegerField(default=0)
    navigation_count = models.PositiveIntegerField(default=0)
    event_sequence = models.PositiveIntegerField(default=0)
    lease_until = models.DateTimeField(null=True)
    deadline = models.DateTimeField()
    control = models.CharField(max_length=12, blank=True)
    error_code = models.CharField(max_length=60, blank=True)
    error = models.CharField(max_length=300, blank=True)
    finished_at = models.DateTimeField(null=True)

    class Meta(Record.Meta):
        constraints = [
            models.UniqueConstraint(fields=["owner", "idempotency_key"], name="job_owner_key"),
        ]
        indexes = [models.Index(fields=["status", "lease_until"])]


class JobEvent(models.Model):
    job = models.ForeignKey(Job, related_name="events", on_delete=models.CASCADE)
    sequence = models.PositiveIntegerField()
    kind = models.CharField(max_length=32)
    data = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sequence"]
        constraints = [
            models.UniqueConstraint(fields=["job", "sequence"], name="job_event_sequence"),
        ]


class Outbox(models.Model):
    job = models.OneToOneField(Job, primary_key=True, on_delete=models.CASCADE)
    published_at = models.DateTimeField(null=True)
    claimed_until = models.DateTimeField(null=True)


class JobCommand(Record):
    job = models.ForeignKey(Job, related_name="commands", on_delete=models.CASCADE)
    key = models.UUIDField()
    action = models.CharField(max_length=12)
    target = models.CharField(max_length=2000)
    applied_at = models.DateTimeField(null=True)
    completed_at = models.DateTimeField(null=True)

    class Meta(Record.Meta):
        constraints = [models.UniqueConstraint(fields=["job", "key"], name="job_command_key")]
