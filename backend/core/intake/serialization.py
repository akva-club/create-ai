"""Public JSON shapes of account conversations."""

from backend.core.common.types import JsonObject
from backend.core.intake.contracts import FACT_KEYS, StoredFact
from backend.core.intake.models import Conversation


def conversation_summary(conversation: Conversation, message_count: int) -> JsonObject:
    """Project a conversation into its history list entry."""
    return {
        "id": str(conversation.id),
        "title": conversation.title,
        "createdAt": conversation.created_at.isoformat(),
        "updatedAt": conversation.updated_at.isoformat(),
        "messageCount": message_count,
    }


def conversation_payload(conversation: Conversation) -> JsonObject:
    """Project a conversation with its messages, kept facts, sources and asked questions."""
    messages = list(conversation.messages.all())
    facts = {key: StoredFact.model_validate(fact) for key, fact in conversation.facts.items()}
    return {
        **conversation_summary(conversation, len(messages)),
        "task": conversation.task or None,
        "messages": [
            {"role": message.role, "content": message.content, "model": message.model or None}
            for message in messages
        ],
        "facts": [
            {"key": key, "value": fact.value, "quote": fact.quote, "edited": fact.edited}
            for key in FACT_KEYS
            if (fact := facts.get(key)) is not None and fact.value is not None
        ],
        "sources": conversation.sources,
        "askedQuestions": conversation.asked,
    }
