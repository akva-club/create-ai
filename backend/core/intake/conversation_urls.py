"""Account conversation routes."""

from django.urls import path

from backend.core.intake.views import conversation, conversations, facts, messages

urlpatterns = [
    path("", conversations, name="conversations"),
    path("<uuid:conversation_id>/", conversation, name="conversation"),
    path("<uuid:conversation_id>/messages/", messages, name="conversation-messages"),
    path("<uuid:conversation_id>/facts/", facts, name="conversation-facts"),
]
