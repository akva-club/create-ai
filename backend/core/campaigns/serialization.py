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
