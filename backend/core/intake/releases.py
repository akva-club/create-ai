"""Persist a proposed project, its opening brief and the conversation as one release."""

from collections.abc import Sequence
from uuid import UUID

from django.db import transaction
from pydantic import ValidationError

from backend.core.briefs.proposals import ReleaseBrief
from backend.core.briefs.services import save_brief
from backend.core.common.types import Actor
from backend.core.errors import DomainError
from backend.core.intake.contracts import IntakeMessage, ReleaseContext, SourceObservation
from backend.core.intake.models import Conversation, ConversationMessage
from backend.core.projects.services import create_project, owned
from backend.core.sessions.services import authenticated
from backend.core.videos.jobs import VideoJobs

MAX_CONVERSATIONS = 200


def check_capacity(user: Actor) -> None:
    """Reject new conversations beyond the account limit before creating records."""
    authenticated(user)
    if Conversation.objects.filter(owner=user).count() >= MAX_CONVERSATIONS:
        raise DomainError("CONVERSATION_LIMIT", "Delete an old conversation to start a new one.")


@transaction.atomic
def create_release(
    user: Actor,
    release: ReleaseContext,
    history: Sequence[IntakeMessage],
    project_id: UUID | None = None,
) -> Conversation:
    """Create one owned release from fresh or signed data, without inspecting the URL again.

    ``project_id`` names the project an uploaded song started with; it takes the found
    title and artist and must not have a brief yet.
    """
    check_capacity(user)
    source = release.source
    if not source.title or not history or history[-1].content != release.reply:
        raise DomainError("VALIDATION_ERROR", "The release history does not match the proposal.")
    if project_id is not None:
        project = owned(user, project_id, lock=True)
        if project.briefs.exists() or Conversation.objects.filter(project=project).exists():
            raise DomainError("VALIDATION_ERROR", "This project already has a brief.")
        project.title = source.title[:200]
        project.artist = (source.artist or "")[:200]
        project.save(update_fields=["title", "artist"])
    else:
        project = create_project(
            user,
            {
                "title": source.title,
                "artist": source.artist
                if source.kind == "track" and source.artist_role == "performer"
                else None,
                "sourceUrl": source.url,
                "tags": [],
            },
        )
        # The video PC starts on the song now, so it is ready when the video section opens.
        VideoJobs.prepare_song(project)
    save_brief(user, project.pk, release.brief.model_dump(mode="json", by_alias=True))
    conversation = Conversation.objects.create(
        owner=user,
        project=project,
        title=source.title[:80],
        task="release_planning",
        sources=[source.model_dump(mode="json", by_alias=True)],
    )
    ConversationMessage.objects.bulk_create(
        ConversationMessage(
            conversation=conversation,
            position=index,
            role=message.role,
            content=message.content,
            model=release.model if index == len(history) - 1 else "",
        )
        for index, message in enumerate(history)
    )
    return conversation


def current_release(
    conversation: Conversation, answer: ConversationMessage
) -> tuple[ReleaseContext, str]:
    """Read the latest linked brief and verified source, enforcing common ownership."""
    project = owned(conversation.owner, conversation.project_id)
    revision = project.briefs.first()
    if revision is None or not conversation.sources:
        raise DomainError("STALE_BRIEF", "The release is missing its source or brief.")
    try:
        context = ReleaseContext(
            source=SourceObservation.model_validate(conversation.sources[-1]),
            brief=ReleaseBrief.model_validate(revision.data),
            model=answer.model,
            reply=answer.content,
        )
    except ValidationError as error:
        raise DomainError("STALE_BRIEF", "The current brief is incompatible with chat.") from error
    return context, str(revision.pk)
