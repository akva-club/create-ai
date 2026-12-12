from pydantic import JsonValue

from backend.core.api.serialization import project_shape, public, stamp
from backend.core.api.shapes import PROVENANCE
from backend.core.common.types import JsonObject
from backend.core.creators.matches import is_inactive
from backend.core.creators.models import DataSnapshot, SearchRun
from backend.core.projects.models import Project


def search_payload(run: SearchRun) -> JsonObject:
    """Order saved matches deterministically and project normalized search metadata."""
    payload = {
        "matches": [],
        "references": [],
        "partialErrors": [],
        "provenance": None,
        **run.result,
        **stamp(run),
        "query": run.query,
        "briefRevisionId": str(run.brief_id),
        "briefVersion": run.brief.version,
        "status": run.status,
        "creditsCharged": run.credits,
    }
    # Inactive creators go last whatever their score; then best fit first. Runs saved
    # before avatars were read have no avatarUrl; it is null for them, not an error.
    payload["matches"] = sorted(
        (
            {
                **match,
                "profile": {"avatarUrl": None, **match["profile"]},
                "inactive": is_inactive(match),
            }
            for match in payload["matches"]
        ),
        key=lambda m: (m["inactive"], -m["contentFitScore"], m["profile"]["providerId"]),
    )
    return public("SearchRun", payload)


def snapshot_provenance(snapshot: DataSnapshot) -> JsonValue:
    """Snapshot provenance."""
    return project_shape({**snapshot.provenance, "snapshotId": str(snapshot.id)}, PROVENANCE)


def audience_payload(snapshot: DataSnapshot) -> JsonObject:
    """Project one audience snapshot through the public contract."""
    return public(
        "AudienceSnapshot",
        {
            **snapshot.data,
            "creatorId": str(snapshot.creator_id),
            "provenance": snapshot_provenance(snapshot),
        },
    )


def audiences(project: Project) -> list[JsonObject]:
    """Return the latest audience snapshot of each creator in the project."""
    result, seen = [], set()
    for snapshot in project.snapshots.filter(
        kind=DataSnapshot.Kind.AUDIENCE, creator__isnull=False
    ):
        if snapshot.creator_id in seen:
            continue
        seen.add(snapshot.creator_id)
        result.append(audience_payload(snapshot))
    return result
