from django.conf import settings
from django.db import models

from backend.core.common.models import Record


class Project(Record):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    title = models.CharField(max_length=200)
    artist = models.CharField(max_length=200)
    source_url = models.URLField(max_length=2000, null=True)
    upload = models.OneToOneField("core.Upload", null=True, on_delete=models.PROTECT)
    tags = models.JSONField(default=list)

    class Meta(Record.Meta):
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(source_url__isnull=False, upload__isnull=True)
                    | models.Q(source_url__isnull=True, upload__isnull=False)
                ),
                name="project_one_source",
            )
        ]
