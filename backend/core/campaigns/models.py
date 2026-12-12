from django.db import models

from backend.core.common.models import Record


class CampaignRun(Record):
    project = models.ForeignKey("core.Project", related_name="campaigns", on_delete=models.CASCADE)
    search = models.ForeignKey("core.SearchRun", on_delete=models.PROTECT, null=True)
    brief = models.ForeignKey("core.BriefRevision", on_delete=models.PROTECT)
    context = models.JSONField(default=dict)
    result = models.JSONField(null=True)
    status = models.CharField(max_length=30, default="RUNNING")
    model = models.CharField(max_length=200, blank=True)
    error = models.TextField(blank=True)
