"""Account conversations that keep history, observed sources and confirmed facts."""

import re
from datetime import date
from uuid import UUID

from django.db import transaction
from django.db.models import Count, QuerySet

from backend.core.briefs.services import save_brief
from backend.core.common.text import normalize_text
from backend.core.common.types import Actor, JsonObject
from backend.core.creators.planning import apply_split
from backend.core.errors import DomainError
from backend.core.intake.contracts import (
    FACT_KEYS,
    BriefDiscussion,
    ConversationHistory,
    FactProposal,
    FactsUpdate,
    IntakeMessage,
    SourceObservation,
    SourceTarget,
    StoredFact,
    TurnAnalysis,
    TurnRequest,
)
from backend.core.intake.models import Conversation, ConversationMessage
from backend.core.intake.receipts import observed_release
from backend.core.intake.releases import check_capacity, create_release, current_release
from backend.core.intake.services import IntakeService
from backend.core.intake.sources import source_target
from backend.core.intake.tabs import tab_view
from backend.core.sessions.services import authenticated

SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


class ConversationService:
    """Run account conversation turns; the model sees recent messages and stored state."""

    MAX_MESSAGES = 200
    WINDOW_MESSAGES = 11
    WINDOW_CHARS = 8000
    EARLIER_REQUESTS = 8
    EARLIER_CHARS = 300
    MAX_SOURCES = 5
    MAX_REFERENCES = 5
    MAX_ASKED = 12
    TITLE_CHARS = 80

    def __init__(self, intake: IntakeService) -> None:
        """Bind the shared intake turn and source reader without performing I/O."""
        self.intake = intake

    def conversations(self, user: Actor) -> QuerySet[Conversation]:
        """Return the account's conversations, newest activity first, with message counts."""
        authenticated(user)
        return Conversation.objects.filter(owner=user).annotate(message_count=Count("messages"))

    def owned(self, user: Actor, conversation_id: UUID, *, lock: bool = False) -> Conversation:
        """Return one conversation of the account; raise NOT_FOUND for any other."""
        authenticated(user)
        conversations = Conversation.objects.select_for_update() if lock else Conversation.objects
        conversation = conversations.filter(pk=conversation_id, owner=user).first()
        if conversation is None:
            raise DomainError("NOT_FOUND", "The conversation is unavailable.")
        return conversation

    @transaction.atomic
    def start(self, user: Actor, history: ConversationHistory) -> Conversation:
        """Create a conversation, keeping complete earlier turns from the browser.

        Only signed guest proposals carry source data into the new account.
        Raises CONVERSATION_LIMIT at the account limit and source errors for bad links.
        """
        authenticated(user)
        if history.source_token:
            release = observed_release(history.source_token)
            if not history.messages or history.messages[0].content != release.source.url:
                raise DomainError("SOURCE_CHANGED", "The history belongs to another project.")
            return create_release(user, release, history.messages)
        for message in history.messages:
            if message.role == "user":
                source_target(message.content)
        check_capacity(user)
        conversation = Conversation.objects.create(owner=user, title=self.title(history.messages))
        ConversationMessage.objects.bulk_create(
            ConversationMessage(
                conversation=conversation,
                position=position,
                role=message.role,
                content=message.content,
            )
            for position, message in enumerate(history.messages)
        )
        return conversation

    def send(
        self, user: Actor, conversation_id: UUID, request: TurnRequest, *, today: date
    ) -> Conversation:
        """Answer the next user message and store the turn with the facts it confirmed.

        The source and model calls run outside any transaction. The turn is stored only
        if no other turn was stored meanwhile; otherwise CONVERSATION_CHANGED is raised.
        """
        conversation = self.owned(user, conversation_id)
        stored = list(conversation.messages.all())
        if len(stored) + 2 > self.MAX_MESSAGES:
            raise DomainError("CONVERSATION_LIMIT", "Start a new conversation to continue.")
        history = [IntakeMessage(role=item.role, content=item.content) for item in stored]
        history.append(IntakeMessage(role="user", content=request.content))
        start = self.window_start(history)
        facts = self.stored_facts(conversation)
        memory: JsonObject = {
            "facts": {key: fact.value for key, fact in facts.items() if fact.value},
            "links": [source["url"] for source in conversation.sources],
            "askedQuestions": conversation.asked,
            "earlierRequests": self.earlier_requests(history, start),
        }
        changed = None
        if conversation.project_id:
            release, revision_id = current_release(conversation, stored[-1])
            if revision_id != request.revision_id:
                raise DomainError("STALE_BRIEF", "The brief changed. Reload the release.")
            previous = release.brief
            budget = tab_view(conversation.project, "budget")
            tab = (
                tab_view(conversation.project, request.section)
                if request.section and request.section != "budget"
                else None
            )
            reference = self.reference(user, conversation, request)
            result = self.intake.discuss(
                history[start:],
                release,
                request.section,
                memory,
                today=today,
                tab=tab,
                reference=reference,
                budget=budget,
            )
            split = result.copy.split if result.copy.intent == "edit" else None
            if previous != release.brief:
                changed = release.brief
            observation = None
        else:
            split = None
            if request.section or request.revision_id:
                raise DomainError("VALIDATION_ERROR", "Select an existing release.")
            target = self.intake.conversation_source(history)
            observation = self.observation(conversation, target, request.allow_paid_sources)
            result = self.intake.respond(history[start:], observation, memory)
        proposals = self.grounded(result.copy, history, start)
        with transaction.atomic():
            conversation = self.owned(user, conversation_id, lock=True)
            if conversation.messages.count() != len(stored):
                raise DomainError(
                    "CONVERSATION_CHANGED", "The conversation changed; reload it and retry."
                )
            if changed is not None:
                save_brief(
                    user,
                    conversation.project_id,
                    changed.model_dump(mode="json", by_alias=True),
                    previous_id=request.revision_id,
                )
            if split is not None:
                apply_split(user, conversation.project_id, split)
            ConversationMessage.objects.bulk_create(
                [
                    ConversationMessage(
                        conversation=conversation,
                        position=len(stored),
                        role="user",
                        content=request.content,
                    ),
                    ConversationMessage(
                        conversation=conversation,
                        position=len(stored) + 1,
                        role="assistant",
                        content=result.copy.reply,
                        model=result.model,
                    ),
                ]
            )
            facts = self.stored_facts(conversation)
            for key, (proposal, position) in proposals.items():
                current = facts.get(key)
                if current is None or position > current.position:
                    facts[key] = StoredFact(
                        value=proposal.value, quote=proposal.quote, position=position, edited=False
                    )
            conversation.facts = {key: fact.model_dump() for key, fact in facts.items()}
            if observation is not None:
                # The source of this turn moves last, so the last source is the current one.
                conversation.sources = [
                    *(item for item in conversation.sources if item["url"] != observation.url),
                    observation.model_dump(mode="json", by_alias=True),
                ][-self.MAX_SOURCES :]
            asked = self.questions(result.copy.reply)
            conversation.asked = [
                *conversation.asked,
                *(question for question in asked if question not in conversation.asked),
            ][-self.MAX_ASKED :]
            conversation.task = result.copy.task
            conversation.title = conversation.title or self.title(history)
            conversation.save()
        return conversation

    @transaction.atomic
    def update_facts(self, user: Actor, conversation_id: UUID, update: FactsUpdate) -> Conversation:
        """Keep the facts the user listed; edits and removals outrank earlier messages."""
        conversation = self.owned(user, conversation_id, lock=True)
        position = conversation.messages.count() - 1
        facts = self.stored_facts(conversation)
        edits = {fact.key: fact.value for fact in update.facts}
        for key in FACT_KEYS:
            current = facts.get(key)
            value = edits.get(key)
            if current is not None and current.value == value:
                continue
            if current is None and value is None:
                continue
            facts[key] = StoredFact(value=value, quote=None, position=position, edited=True)
        conversation.facts = {key: fact.model_dump() for key, fact in facts.items()}
        conversation.save()
        return conversation

    def delete(self, user: Actor, conversation_id: UUID) -> None:
        """Delete one conversation of the account with its messages."""
        self.owned(user, conversation_id).delete()

    def window_start(self, history: list[IntakeMessage]) -> int:
        """Return where the recent turns the model reads begin; always a user message."""
        start = len(history) - 1
        total = len(history[start].content)
        while start >= 2 and len(history) - start + 2 <= self.WINDOW_MESSAGES:
            turn = len(history[start - 2].content) + len(history[start - 1].content)
            if total + turn > self.WINDOW_CHARS:
                break
            total += turn
            start -= 2
        return start

    def earlier_requests(self, history: list[IntakeMessage], start: int) -> list[str]:
        """Return the latest user messages before the window, each clipped, oldest first."""
        older = [
            message.content[: self.EARLIER_CHARS]
            for message in history[:start]
            if message.role == "user"
        ]
        return older[-self.EARLIER_REQUESTS :]

    def observation(
        self, conversation: Conversation, target: SourceTarget | None, allow_paid: bool
    ) -> SourceObservation | None:
        """Return the source for a turn.

        A link read earlier in the conversation is reused without another request.
        """
        if target is None:
            return None
        for item in conversation.sources:
            if item["url"] == target.url:
                return SourceObservation.model_validate(item)
        return self.intake.inspect(target, conversation.owner, allow_paid)

    def reference(
        self, user: Actor, conversation: Conversation, request: TurnRequest
    ) -> SourceObservation | None:
        """Read the TikTok link of a release message as an example, at most once per URL.

        Other links, or several in one message, stay unread references. A new lookup uses
        one provider credit and raises SPEND_CONFIRMATION_REQUIRED unless the message
        allows it. The result is stored at once, so a failed reply never pays twice.
        """
        try:
            target = source_target(request.content)
        except DomainError:
            return None
        if target is None or target.provider != "TikTok":
            return None
        for item in conversation.references:
            if item["url"] == target.url:
                return SourceObservation.model_validate(item)
        observation = self.intake.inspect(target, user, request.allow_paid_sources)
        with transaction.atomic():
            locked = self.owned(user, conversation.pk, lock=True)
            locked.references = [
                *(item for item in locked.references if item["url"] != observation.url),
                observation.model_dump(mode="json", by_alias=True),
            ][-self.MAX_REFERENCES :]
            locked.save(update_fields=["references"])
        return observation

    def grounded(
        self, analysis: TurnAnalysis | BriefDiscussion, history: list[IntakeMessage], start: int
    ) -> dict[str, tuple[FactProposal, int]]:
        """Keep proposed facts quoted from a recent user message, with that message's position.

        A value must be English apart from the quote; anything else is dropped.
        """
        accepted: dict[str, tuple[FactProposal, int]] = {}
        for proposal in analysis.facts:
            quote = normalize_text(proposal.quote)
            position = next(
                (
                    index
                    for index in range(len(history) - 1, start - 1, -1)
                    if history[index].role == "user"
                    and quote in normalize_text(history[index].content)
                ),
                None,
            )
            if position is None or not self.intake.plain(proposal.value, [proposal.quote]):
                continue
            if proposal.key not in accepted or position >= accepted[proposal.key][1]:
                accepted[proposal.key] = (proposal, position)
        return accepted

    @staticmethod
    def stored_facts(conversation: Conversation) -> dict[str, StoredFact]:
        """Read the conversation's stored facts and removals."""
        return {key: StoredFact.model_validate(fact) for key, fact in conversation.facts.items()}

    @staticmethod
    def questions(reply: str) -> list[str]:
        """Return the questions an answer asked."""
        sentences = SENTENCE_END.split(reply.strip())
        return [sentence for sentence in sentences if sentence.endswith("?")]

    def title(self, messages: list[IntakeMessage]) -> str:
        """Name a conversation after its first user message."""
        first = next((message.content for message in messages if message.role == "user"), "")
        return " ".join(first.split())[: self.TITLE_CHARS]
