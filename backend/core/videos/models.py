from django.db import models

from backend.core.common.models import Record


class VideoTemplate(Record):
    project = models.ForeignKey(
        "core.Project", related_name="video_templates", on_delete=models.CASCADE
    )
    brief = models.ForeignKey("core.BriefRevision", on_delete=models.PROTECT)
    search = models.ForeignKey("core.SearchRun", null=True, on_delete=models.PROTECT)
    research = models.ForeignKey("core.IdeaResearchRun", null=True, on_delete=models.PROTECT)
    data = models.JSONField(default=dict)
    generation_mode = models.CharField(max_length=30, default="NOT_RUN")
    model = models.CharField(max_length=200, blank=True)
    error = models.TextField(blank=True)


class VideoRender(Record):
    project = models.ForeignKey(
        "core.Project", related_name="video_renders", on_delete=models.CASCADE
    )
    template = models.ForeignKey("core.VideoTemplate", on_delete=models.PROTECT)
    upload = models.ForeignKey("core.Upload", on_delete=models.PROTECT)
    status = models.CharField(max_length=30, default="RENDERING")
    config = models.JSONField(default=dict)
    file_path = models.TextField(null=True)
    error = models.TextField(blank=True)
    finished_at = models.DateTimeField(null=True)
