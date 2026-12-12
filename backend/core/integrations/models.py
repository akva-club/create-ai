from django.db import models

from backend.core.common.models import Record


class ApiCall(Record):
    project = models.ForeignKey("core.Project", null=True, on_delete=models.PROTECT)
    endpoint = models.CharField(max_length=255)
    operation_id = models.UUIDField(null=True, db_index=True)
    estimated = models.PositiveIntegerField()
    charged = models.PositiveIntegerField(null=True)
    remaining = models.PositiveIntegerField(null=True)
    status = models.CharField(
        max_length=20,
        choices=[(value, value) for value in ("RESERVED", "SUCCESS", "ERROR", "UNKNOWN")],
        default="RESERVED",
    )
    latency_ms = models.PositiveIntegerField(null=True)
    finished_at = models.DateTimeField(null=True)
