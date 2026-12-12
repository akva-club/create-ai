"""Allowlisted browser operation state and immutable capture metadata."""

from backend.core.common.types import JsonObject
from backend.core.jobs.models import Job


def present(job: Job) -> JsonObject:
    """Present public state without raw artifacts, worker addresses, or account identifiers."""
    return {
        "id": str(job.id),
        "status": job.status,
        "epoch": job.epoch,
        "target": job.input["target"],
        "sequence": job.event_sequence,
        "deadline": job.deadline.isoformat(),
        "code": job.error_code,
        "message": job.error,
        "captures": [
            {
                "id": str(capture.id),
                "url": capture.url,
                "title": capture.title,
                "text": capture.text,
                "hash": capture.content_hash,
                "observedAt": capture.created_at.isoformat(),
                "parserVersion": capture.parser_version,
            }
            for capture in job.captures.order_by("created_at")
        ],
    }
