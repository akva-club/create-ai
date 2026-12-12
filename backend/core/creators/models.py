from django.db import models

from backend.core.common.models import Record


class Creator(Record):
    provider_id = models.CharField(max_length=200, unique=True)
    handle = models.CharField(max_length=200)
    profile_url = models.URLField(max_length=2000)


class DataSnapshot(Record):
    class Kind(models.TextChoices):
        SEARCH = "SEARCH"
        PROFILE = "PROFILE"
        VIDEOS = "VIDEOS"
        REFERENCES = "REFERENCES"
        AUDIENCE = "AUDIENCE"
        RESEARCH = "RESEARCH"

    project = models.ForeignKey("core.Project", related_name="snapshots", on_delete=models.CASCADE)
    creator = models.ForeignKey("core.Creator", null=True, on_delete=models.PROTECT)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    endpoint = models.CharField(max_length=255)
    cache_key = models.CharField(max_length=255, db_index=True)
    data = models.JSONField(default=dict)
    provenance = models.JSONField(default=dict)


class SearchRun(Record):
    project = models.ForeignKey("core.Project", related_name="searches", on_delete=models.CASCADE)
    brief = models.ForeignKey("core.BriefRevision", on_delete=models.PROTECT)
    query = models.CharField(max_length=200)
    status = models.CharField(max_length=30, default="RUNNING")
    result = models.JSONField(default=dict)
    credits = models.PositiveIntegerField(default=0)
    finished_at = models.DateTimeField(null=True)


class ShortlistItem(Record):
    project = models.ForeignKey("core.Project", related_name="shortlist", on_delete=models.CASCADE)
    creator = models.ForeignKey("core.Creator", on_delete=models.PROTECT)
    rate_minor = models.IntegerField(null=True)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "creator"], name="shortlist_project_creator"
            ),
            models.CheckConstraint(
                condition=models.Q(rate_minor__isnull=True)
                | models.Q(rate_minor__gte=0, rate_minor__lte=100_000_000),
                name="shortlist_rate_range",
            ),
        ]
