from django.conf import settings
from django.db import models

from backend.core.common.models import Record


class Upload(Record):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    file_path = models.TextField()
    filename = models.CharField(max_length=255)
    duration = models.FloatField(null=True)
    tags = models.JSONField(default=dict)
