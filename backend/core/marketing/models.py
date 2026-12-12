"""Marketing artifacts belong to a single immutable release brief."""

from django.db import models

from backend.core.common.models import Record


class MarketingPlan(Record):
    brief = models.OneToOneField("core.BriefRevision", on_delete=models.CASCADE)
    content = models.JSONField()
    trend_digest = models.CharField(max_length=64, blank=True, default="")
    model = models.CharField(max_length=200)


class MarketingSearch(Record):
    brief = models.ForeignKey("core.BriefRevision", on_delete=models.CASCADE)
    job = models.OneToOneField("core.Job", on_delete=models.CASCADE)
    channel = models.CharField(max_length=32)


class MarketingTrend(Record):
    """Keep the request and its cost on the brief while sharing cached project snapshots."""

    brief = models.ForeignKey("core.BriefRevision", on_delete=models.CASCADE)
    snapshot = models.ForeignKey("core.DataSnapshot", on_delete=models.CASCADE)
    search = models.JSONField()
    cached = models.BooleanField()
    credits = models.PositiveIntegerField()


class Placement(Record):
    capture = models.OneToOneField("core.PageCapture", on_delete=models.CASCADE)
    stage = models.CharField(max_length=20)
    cost_minor = models.PositiveIntegerField(null=True)
    notes = models.CharField(max_length=600)
    pitch = models.CharField(max_length=2000)


class MarketingResult(Record):
    brief = models.ForeignKey("core.BriefRevision", on_delete=models.CASCADE)
    channel = models.CharField(max_length=80)
    day = models.DateField()
    spend_minor = models.PositiveIntegerField()
    impressions = models.PositiveIntegerField(null=True)
    reactions = models.PositiveIntegerField(null=True)
    shares = models.PositiveIntegerField(null=True)
    clicks = models.PositiveIntegerField(null=True)
    listeners = models.PositiveIntegerField(null=True)
    mentions = models.PositiveIntegerField(null=True)
    sound_uses = models.PositiveIntegerField(null=True)
    playlist_adds = models.PositiveIntegerField(null=True)

    class Meta:
        ordering = ["-day", "-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["brief", "channel", "day"], name="marketing_daily")
        ]


class ListeningPage(Record):
    brief = models.ForeignKey("core.BriefRevision", on_delete=models.CASCADE)
    channel = models.CharField(max_length=80)
    active = models.BooleanField(default=True)
    key = models.UUIDField(unique=True)


class ListeningDestination(Record):
    page = models.ForeignKey(ListeningPage, on_delete=models.CASCADE, related_name="destinations")
    service = models.CharField(max_length=30)
    url = models.URLField(max_length=2000)
    clicks = models.PositiveBigIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["page", "service"], name="listening_service")
        ]
