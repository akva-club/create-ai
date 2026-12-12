"""Read the free ScrapeCreators credit balance of every configured key."""

from django.core.management.base import BaseCommand, CommandError, CommandParser

from backend.core.application import provider_gateway
from backend.core.errors import DomainError


class Command(BaseCommand):
    help = "Check provider credit balances (free); no search, profile or model calls."

    def add_arguments(self, parser: CommandParser) -> None:
        """Expose the read-only option that skips the provider."""
        parser.add_argument(
            "--ledger-only",
            action="store_true",
            help="Show the quota from the ledger without contacting the provider.",
        )

    def handle(self, *args: str, **options: object) -> None:
        """Print remaining credits per key fingerprint and the spendable amount."""
        try:
            gateway = provider_gateway()
            status = gateway.quota_status() if options["ledger_only"] else gateway.refresh_balance()
        except DomainError as error:
            raise CommandError(f"{error.code}: {error.message}") from error
        retired = gateway.ledger.keys.retired()
        for key_id in gateway.ledger.keys.key_ids:
            remaining = status.remaining_by_key.get(key_id)
            state = f" (retired: {retired[key_id]})" if key_id in retired else ""
            shown = "unknown" if remaining is None else str(remaining)
            self.stdout.write(f"key {key_id}: {shown} credits{state}")
        self.stdout.write(
            self.style.SUCCESS(
                f"Remaining {status.credits_remaining}, committed {status.credits_committed}, "
                f"available to spend {status.available_to_spend} "
                f"(limit {status.spend_limit}, reserve {status.credit_reserve}, "
                f"unresolved calls {status.unresolved_calls})."
            )
        )
