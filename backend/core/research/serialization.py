from backend.core.api.serialization import public, stamp
from backend.core.common.types import JsonObject
from backend.core.research.models import IdeaResearchRun


def research_payload(run: IdeaResearchRun) -> JsonObject:
    """Serialize saved research metadata and allowlisted evidence content."""
    return public(
        "IdeaResearchRun",
        {
            **stamp(run),
            "finishedAt": run.finished_at.isoformat() if run.finished_at else None,
            "briefRevisionId": str(run.brief_id),
            "briefVersion": run.brief.version,
            "queries": run.queries,
            "days": run.days,
            "language": run.language,
            "status": run.status,
            "generationMode": run.generation_mode,
            "model": run.model,
            "error": run.error,
            "creditsCharged": run.credits,
            "data": run.result,
        },
    )
