"""The recipient identity required for deterministic invitation addressing."""

from typing import Protocol


class Recipient(Protocol):
    @property
    def handle(self) -> str:
        """Expose the selected recipient's public handle."""
        ...
