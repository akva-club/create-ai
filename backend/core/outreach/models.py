from django.db import models
from django.db.models.functions import Length
from django.db.models.lookups import GreaterThanOrEqual, LessThanOrEqual

from backend.core.common.models import Record


class DraftRevision(Record):
    project = models.ForeignKey("core.Project", related_name="drafts", on_delete=models.CASCADE)
    creator = models.ForeignKey("core.Creator", on_delete=models.PROTECT)
    body = models.CharField(max_length=4000)

    class Meta(Record.Meta):
        constraints = [
            models.CheckConstraint(
                condition=GreaterThanOrEqual(Length("body"), 1)
                & LessThanOrEqual(Length("body"), 4000),
                name="draft_body_length",
            )
        ]
