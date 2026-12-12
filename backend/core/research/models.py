from django.db import models

from backend.core.common.models import Record


class IdeaResearchRun(Record):
    project = models.ForeignKey(
        "core.Project", related_name="idea_research_runs", on_delete=models.CASCADE
    )
    brief = models.ForeignKey("core.BriefRevision", on_delete=models.PROTECT)
    queries = models.JSONField(default=list)
    days = models.PositiveIntegerField(default=7)
    language = models.CharField(max_length=10, default="uk")
    status = models.CharField(max_length=30, default="RUNNING")
    result = models.JSONField(default=dict)
    generation_mode = models.CharField(max_length=30, default="NOT_RUN")
    model = models.CharField(max_length=200, blank=True)
    error = models.TextField(blank=True)
    credits = models.PositiveIntegerField(default=0)
    finished_at = models.DateTimeField(null=True)
    parent_run = models.ForeignKey("self", null=True, on_delete=models.PROTECT)
