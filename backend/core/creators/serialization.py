from pydantic import JsonValue

from backend.core.api.serialization import project_shape, public, stamp
from backend.core.api.shapes import PROVENANCE
from backend.core.common.types import JsonObject
from backend.core.creators.matches import is_inactive
from backend.core.creators.models import DataSnapshot, SearchRun
from backend.core.projects.models import Project


def _search_videos(videos: list[JsonObject]) -> list[JsonObject]:
    """Expose unknown covers as null for stored search videos that predate thumbnails."""
    return [{"coverUrl": None, **video} for video in videos]


def search_payload(run: SearchRun) -> JsonObject:
    """Order saved matches deterministically and project normalized search metadata."""
    payload = {
        "matches": [],
        "excluded": [],
        "discovery": None,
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
    # Older snapshots lack some profile fields. Reading history never refreshes them.
    payload["references"] = _search_videos(payload["references"])
    payload["matches"] = sorted(
        (
            {
                "matchedDirections": [],
                "sourceVideoId": None,
                **match,
                "profile": {
                    "avatarUrl": None,
                    "followingCount": None,
                    "likeCount": None,
                    "verified": None,
                    **match["profile"],
                },
                "videos": _search_videos(match["videos"]),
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
