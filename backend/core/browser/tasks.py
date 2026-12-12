"""The one queued browser executor; duplicate deliveries cannot acquire the same epoch."""

import asyncio
from uuid import UUID

from backend.core.browser.runtime import BrowserSession
from backend.core.errors import DomainError
from backend.core.jobs.models import Job
from backend.core.jobs.services import claim, finish
from backend.queue import app


@app.task(name="browser.collect", acks_late=True, reject_on_worker_lost=True)
def collect(job_id: str) -> None:
    """Run one bounded browser session; persist a truthful failure before propagating it."""
    identifier = UUID(job_id)
    epoch = claim(identifier)
    if epoch is None:
        return
    try:
        asyncio.run(BrowserSession(identifier, epoch).run())
    except DomainError as error:
        finish(identifier, epoch, Job.Status.FAILED, error.code, error.message)
        raise
    finally:
        finish(
            identifier,
            epoch,
            Job.Status.FAILED,
            "WORKER_FAILURE",
            "The browser worker stopped before completion.",
        )
