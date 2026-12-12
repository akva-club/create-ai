from pydantic import JsonValue

from backend.core.api.serialization import project_shape, public, stamp
from backend.core.api.shapes import PROVENANCE
from backend.core.common.types import JsonObject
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
    payload["matches"] = sorted(
        payload["matches"], key=lambda m: (-m["contentFitScore"], m["profile"]["providerId"])
    )
    return public("SearchRun", payload)


def snapshot_provenance(snapshot: DataSnapshot) -> JsonValue:
    """Snapshot provenance."""
    return project_shape({**snapshot.provenance, "snapshotId": str(snapshot.id)}, PROVENANCE)


def audiences(project: Project) -> list[JsonObject]:
    """Audiences."""
    result, seen = [], set()
    for snapshot in project.snapshots.filter(
        kind=DataSnapshot.Kind.AUDIENCE, creator__isnull=False
    ):
        if snapshot.creator_id in seen:
            continue
        seen.add(snapshot.creator_id)
        result.append(
            public(
                "AudienceSnapshot",
                {
                    **snapshot.data,
                    "creatorId": str(snapshot.creator_id),
                    "provenance": snapshot_provenance(snapshot),
                },
            )
        )
    return result
