"""Publish durable browser work and reconcile leases until the process is stopped."""

import logging
import time

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone
from kombu.exceptions import OperationalError

from backend.core.jobs.dispatch import recover, reserve_publication
from backend.core.jobs.models import Outbox
from backend.queue import app

LOGGER = logging.getLogger(__name__)


class Command(BaseCommand):
    help = __doc__

    def handle(self, *args: str, **options: object) -> None:
        """Relay outside transactions; a failed publish remains recoverable in the outbox."""
        while True:
            recover()
            identifier = reserve_publication()
            if identifier is None:
                time.sleep(0.5)
                continue
            try:
                app.send_task(
                    "browser.collect",
                    args=[str(identifier)],
                    queue=settings.BROWSER_QUEUE,
                    retry=False,
                )
            except OperationalError:
                LOGGER.error("Browser broker publication failed; the durable outbox will retry.")
                time.sleep(1)
            else:
                Outbox.objects.filter(job_id=identifier).update(
                    published_at=timezone.now(), claimed_until=None
                )
