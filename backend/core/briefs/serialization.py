from backend.core.api.serialization import public, stamp
from backend.core.briefs.models import BriefRevision
from backend.core.common.types import JsonObject


def brief_payload(brief: BriefRevision) -> JsonObject:
    """Project the saved brief identity, version, and fields into the public contract."""
    return public(
        "BriefRevision",
        {
            "promotion": "track",
            "actions": None,
            "estimate": None,
            **brief.data,
            **stamp(brief),
            "version": brief.version,
        },
    )
