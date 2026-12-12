from backend.core.api.serialization import public, stamp
from backend.core.campaigns.models import CampaignRun
from backend.core.common.types import JsonObject


def campaign_payload(run: CampaignRun) -> JsonObject:
    """Expose saved campaign output and relational identities without internal context."""
    result = (
        None
        if run.result is None
        else {
            **run.result,
            "briefRevisionId": str(run.brief_id),
            "searchRunId": str(run.search_id) if run.search_id else None,
        }
    )
    if result is not None and "options" not in result:
        # Project older saved calendars without changing their persisted copy.
        result.update(
            options=None, revision=None, targetPosts=None, marketingUsed=None, learning=None
        )
        result["planItems"] = [
            dict(
                item,
                direction=None,
                researchIdeaId=None,
                metric=None,
                status=None,
                locked=None,
                videoUrl=None,
                observation=None,
            )
            for item in result.get("planItems", [])
        ]
        result["videoScripts"] = [
            dict(script, alternateHook=None, cta=None, hypothesis=None)
            for script in result.get("videoScripts", [])
        ]
    return public(
        "CampaignRun",
        {
            **stamp(run),
            "status": run.status,
            "model": run.model,
            "error": run.error,
            "result": result,
        },
    )
