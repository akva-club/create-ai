from django.db import models

from backend.core.common.models import Record


class BriefRevision(Record):
    project = models.ForeignKey("core.Project", related_name="briefs", on_delete=models.CASCADE)
    version = models.PositiveIntegerField()
    data = models.JSONField()

    class Meta:
        ordering = ["-version"]
        constraints = [
            models.UniqueConstraint(fields=["project", "version"], name="brief_project_version"),
            models.CheckConstraint(
                condition=models.Q(version__gte=1), name="brief_version_positive"
            ),
        ]
