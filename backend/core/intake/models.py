from django.conf import settings
from django.db import models

from backend.core.common.models import Record


class Conversation(Record):
    """An account conversation with the facts and sources confirmed during it.

    ``sources`` ends with the release source; ``references`` keeps TikTok links read as
    examples in release chat, so each is paid for once.
    """

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, related_name="conversations", on_delete=models.CASCADE
    )
    project = models.OneToOneField(
        "core.Project", related_name="conversation", on_delete=models.CASCADE, null=True
    )
    title = models.CharField(max_length=80, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    task = models.CharField(max_length=32, blank=True)
    facts = models.JSONField(default=dict)
    sources = models.JSONField(default=list)
    references = models.JSONField(default=list)
    asked = models.JSONField(default=list)

    class Meta:
        ordering = ["-updated_at", "-id"]
        indexes = [models.Index(fields=["owner", "-updated_at"], name="conversation_owner_updated")]


class ConversationMessage(Record):
    """One stored message; assistant messages keep the model that wrote them."""

    conversation = models.ForeignKey(
        Conversation, related_name="messages", on_delete=models.CASCADE
    )
    position = models.PositiveIntegerField()
    role = models.CharField(max_length=10, choices=[("user", "user"), ("assistant", "assistant")])
    content = models.TextField()
    model = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(
                fields=["conversation", "position"], name="conversation_message_position"
            )
        ]
