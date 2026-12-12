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
        TRENDING = "TRENDING"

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
    included = models.BooleanField(default=True)
    quote_minor = models.PositiveIntegerField(null=True)
    posts = models.PositiveSmallIntegerField(default=1)
    deadline = models.DateField(null=True)
    payment_status = models.CharField(max_length=12, default="Planned")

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
            models.CheckConstraint(
                condition=models.Q(posts__range=(1, 100), quote_minor__lte=100_000_000),
                name="shortlist_package_limits",
            ),
            models.CheckConstraint(
                condition=models.Q(payment_status__in=["Planned", "Quoted"])
                | models.Q(
                    payment_status__in=["Committed", "Paid"],
                    included=True,
                    rate_minor__isnull=False,
                ),
                name="shortlist_obligation",
            ),
        ]


class BudgetRevision(Record):
    """Immutable campaign allocation and expense snapshot at the time of application."""

    brief = models.ForeignKey("core.BriefRevision", on_delete=models.CASCADE)
    plan = models.JSONField()
    packages = models.JSONField()
