"""Read the free ScrapeCreators credit balance of every configured key."""

from django.core.management.base import BaseCommand, CommandError, CommandParser

from backend.core.application import credit_account, credit_ledger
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
            account = credit_account()
            status = credit_ledger().status() if options["ledger_only"] else account.refresh()
        except DomainError as error:
            raise CommandError(f"{error.code}: {error.message}") from error
        for balance in account.balances(status):
            shown = "unknown" if balance.remaining is None else str(balance.remaining)
            state = f" (retired: {balance.retired_reason})" if balance.retired_reason else ""
            self.stdout.write(f"key {balance.key_id}: {shown} credits{state}")
        self.stdout.write(
            self.style.SUCCESS(
                f"Remaining {status.credits_remaining}, committed {status.credits_committed}, "
                f"available to spend {status.available_to_spend} "
                f"(limit {status.spend_limit}, reserve {status.credit_reserve}, "
                f"unresolved calls {status.unresolved_calls})."
            )
        )
