from backend.core.api.serialization import stamp
from backend.core.common.types import JsonObject
from backend.core.outreach.models import DraftRevision


def draft_payload(draft: DraftRevision) -> JsonObject:
    """Serialize an immutable draft revision without changing the saved user text."""
    return {**stamp(draft), "creatorId": str(draft.creator_id), "body": draft.body}
