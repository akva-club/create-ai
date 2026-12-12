"""Create or explicitly reset the configured demo account without product data."""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction


class Command(BaseCommand):
    help = "Create the demo account; change its password only with --reset-password."

    def add_arguments(self, parser: CommandParser) -> None:
        """Expose the explicit password-reset option."""
        parser.add_argument("--reset-password", action="store_true")

    @transaction.atomic
    def handle(self, *args: str, **options: object) -> None:
        """Require a configured password when creating or resetting the account."""
        users = get_user_model().objects
        user = users.filter(username="demo").first()
        created = user is None
        if created or options["reset_password"]:
            if not settings.DEMO_PASSWORD:
                raise CommandError(
                    "DEMO_PASSWORD must be configured before account creation or reset."
                )
            if created:
                user = users.create_user(username="demo", password=settings.DEMO_PASSWORD)
            else:
                user.set_password(settings.DEMO_PASSWORD)
                user.save(update_fields=["password"])
        state = (
            "created" if created else "password reset" if options["reset_password"] else "unchanged"
        )
        self.stdout.write(
            self.style.SUCCESS(f"Demo account {state}; no product records were added.")
        )
