"""Public JSON shapes of account conversations."""

from backend.core.common.types import JsonObject
from backend.core.intake.contracts import FACT_KEYS, IntakeResponse, SourceObservation, StoredFact
from backend.core.intake.models import Conversation, ConversationMessage
from backend.core.intake.releases import current_release


def conversation_summary(conversation: Conversation, message_count: int) -> JsonObject:
    """Project a conversation into its history list entry."""
    return {
        "id": str(conversation.id),
        "title": conversation.title,
        "createdAt": conversation.created_at.isoformat(),
        "updatedAt": conversation.updated_at.isoformat(),
        "messageCount": message_count,
    }


def release_result(conversation: Conversation, answer: ConversationMessage) -> IntakeResponse:
    """Expose the current proposal alongside the account's actual project and revision."""
    release, revision_id = current_release(conversation, answer)
    return IntakeResponse(
        task="release_planning",
        reply=release.reply,
        model=release.model,
        source=release.source,
        brief=release.brief,
        project_id=str(conversation.project_id),
        revision_id=revision_id,
        conversation_id=str(conversation.pk),
    )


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
        "sources": [
            SourceObservation.model_validate(item).model_dump(mode="json", by_alias=True)
            for item in conversation.sources
        ],
        "release": release_result(conversation, messages[-1]).model_dump(mode="json", by_alias=True)
        if conversation.project_id
        else None,
        "askedQuestions": conversation.asked,
    }
