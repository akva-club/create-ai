"""Immutable page captures collected by one owned browser operation."""

from django.db import models

from backend.core.common.models import Record


class PageCapture(Record):
    job = models.ForeignKey("core.Job", related_name="captures", on_delete=models.CASCADE)
    url = models.URLField(max_length=2000)
    title = models.CharField(max_length=500)
    text = models.TextField()
    content_hash = models.CharField(max_length=64)
    artifact_path = models.CharField(max_length=200)
    byte_size = models.PositiveIntegerField()
    parser_version = models.CharField(max_length=30, default="page-text-v1")

    class Meta(Record.Meta):
        constraints = [
            models.UniqueConstraint(fields=["job", "url", "content_hash"], name="capture_version"),
        ]
